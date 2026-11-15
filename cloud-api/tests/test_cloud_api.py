import os
import tempfile
import unittest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.core.database import get_db
from app.models import Base


class CloudApiTests(unittest.TestCase):
    def setUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.engine = create_engine(
            "sqlite+pysqlite:///" + self.db_path,
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        factory = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

        def override_db():
            db = factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        registered = self.client.post("/api/v1/auth/register", json={
            "email": "cloud-user@example.com",
            "password": "Long-unique-password-2026!",
            "display_name": "Cloud User",
        })
        token = registered.json()["development_verification_token"]
        self.client.post("/api/v1/auth/verify-email", json={"token": token})
        self.client.post("/api/v1/auth/login", json={
            "email": "cloud-user@example.com",
            "password": "Long-unique-password-2026!",
        })

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        os.unlink(self.db_path)

    def test_device_registration_heartbeat_and_task_lifecycle(self):
        registered = self.client.post("/api/v1/devices/register", json={
            "device_id": "desktop-main-0001",
            "app_version": "0.1.0",
            "platform": "windows",
            "capabilities": ["media-analysis", "premiere-bridge"],
        })
        self.assertEqual(registered.status_code, 200, registered.text)
        self.assertTrue(registered.json()["registered"])
        heartbeat = self.client.post("/api/v1/devices/heartbeat", json={
            "device_id": "desktop-main-0001", "app_version": "0.1.0", "state": "busy"
        })
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        task = self.client.post("/api/v1/tasks", json={
            "task_type": "creative_plan",
            "profile": "commercial",
            "prompt": "Prepare a product video creative plan.",
            "device_id": "desktop-main-0001",
            "options": {"aspect_ratio": "9:16"},
        })
        self.assertEqual(task.status_code, 201, task.text)
        task_id = task.json()["id"]
        self.assertEqual(task.json()["status"], "queued")
        self.assertEqual(self.client.get("/api/v1/tasks").json()["tasks"][0]["id"], task_id)
        cancelled = self.client.post(f"/api/v1/tasks/{task_id}/cancel")
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["task"]["status"], "cancelled")

    def test_task_rejects_local_paths_and_media_file_fields(self):
        result = self.client.post("/api/v1/tasks", json={
            "task_type": "media_analysis",
            "profile": "commercial",
            "options": {"source_path": "C:\\Users\\user\\Videos\\clip.mp4"},
        })
        self.assertEqual(result.status_code, 422)
        result = self.client.post("/api/v1/tasks", json={
            "task_type": "media_analysis",
            "profile": "commercial",
            "options": {"file_path": "not-allowed"},
        })
        self.assertEqual(result.status_code, 422)

    def test_task_requires_account_session(self):
        self.client.post("/api/v1/auth/logout")
        result = self.client.get("/api/v1/tasks")
        self.assertEqual(result.status_code, 401)


if __name__ == "__main__":
    unittest.main()
