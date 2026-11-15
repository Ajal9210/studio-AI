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
        result = self.client.post("/api/v1/tasks", json={
            "task_type": "media_analysis",
            "profile": "commercial",
            "prompt": "Please analyse C:\\\\Users\\\\user\\\\Videos\\\\clip.mp4",
        })
        self.assertEqual(result.status_code, 422)
        result = self.client.post("/api/v1/tasks", json={
            "task_type": "media_analysis",
            "profile": "commercial",
            "options": {"sourcePath": "C:\\\\Users\\\\user\\\\Videos\\\\clip.mp4"},
        })
        self.assertEqual(result.status_code, 422)

    def test_task_requires_account_session(self):
        self.client.post("/api/v1/auth/logout")
        result = self.client.get("/api/v1/tasks")
        self.assertEqual(result.status_code, 401)


    def test_device_claim_and_complete_task_lifecycle(self):
        device_id = "desktop-worker-0001"
        registered = self.client.post("/api/v1/devices/register", json={
            "device_id": device_id,
            "app_version": "0.1.0",
            "platform": "windows",
            "capabilities": ["render-planning"],
        })
        self.assertEqual(registered.status_code, 200, registered.text)
        created = self.client.post("/api/v1/tasks", json={
            "task_type": "creative_plan",
            "profile": "commercial",
            "prompt": "Create a short product-video plan.",
            "device_id": device_id,
            "options": {"aspect_ratio": "9:16"},
        })
        self.assertEqual(created.status_code, 201, created.text)
        task_id = created.json()["id"]

        claimed = self.client.post("/api/v1/tasks/claim", json={"device_id": device_id})
        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json()["task"]["id"], task_id)
        self.assertEqual(claimed.json()["task"]["status"], "running")

        empty_claim = self.client.post("/api/v1/tasks/claim", json={"device_id": device_id})
        self.assertIsNone(empty_claim.json()["task"])

        completed = self.client.post(f"/api/v1/tasks/{task_id}/complete", json={
            "device_id": device_id,
            "result": {"summary": "A 30-second product film.", "shots": [{"duration": 4}]},
        })
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertTrue(completed.json()["completed"])
        self.assertEqual(completed.json()["task"]["status"], "completed")
        self.assertEqual(
            self.client.get(f"/api/v1/tasks/{task_id}").json()["result"]["summary"],
            "A 30-second product film.",
        )

    def test_task_claim_and_completion_are_device_scoped(self):
        first = "desktop-worker-0001"
        second = "desktop-worker-0002"
        for device_id in (first, second):
            self.client.post("/api/v1/devices/register", json={
                "device_id": device_id,
                "app_version": "0.1.0",
                "platform": "windows",
                "capabilities": [],
            })
        created = self.client.post("/api/v1/tasks", json={
            "task_type": "script",
            "profile": "social_media",
            "prompt": "Write a short script.",
            "device_id": first,
        })
        task_id = created.json()["id"]
        wrong_claim = self.client.post("/api/v1/tasks/claim", json={"device_id": second})
        self.assertIsNone(wrong_claim.json()["task"])
        claimed = self.client.post("/api/v1/tasks/claim", json={"device_id": first})
        self.assertEqual(claimed.json()["task"]["id"], task_id)
        wrong_complete = self.client.post(f"/api/v1/tasks/{task_id}/complete", json={
            "device_id": second, "result": {"summary": "forbidden"},
        })
        self.assertEqual(wrong_complete.status_code, 404)

    def test_task_result_rejects_local_paths_and_oversized_payload(self):
        device_id = "desktop-worker-0001"
        self.client.post("/api/v1/devices/register", json={
            "device_id": device_id,
            "app_version": "0.1.0",
            "platform": "windows",
            "capabilities": [],
        })
        created = self.client.post("/api/v1/tasks", json={
            "task_type": "creative_plan", "profile": "commercial",
            "prompt": "Plan", "device_id": device_id,
        })
        task_id = created.json()["id"]
        self.client.post("/api/v1/tasks/claim", json={"device_id": device_id})
        unsafe = self.client.post(f"/api/v1/tasks/{task_id}/complete", json={
            "device_id": device_id, "result": {"source_path": "C:\\\\Media\\\\clip.mp4"},
        })
        self.assertEqual(unsafe.status_code, 422)
        large = self.client.post(f"/api/v1/tasks/{task_id}/complete", json={
            "device_id": device_id, "result": {"text": "x" * 70000},
        })
        self.assertEqual(large.status_code, 422)


    def test_running_task_cancellation_and_failure_acknowledgement(self):
        device_id = "desktop-worker-0003"
        self.client.post("/api/v1/devices/register", json={
            "device_id": device_id,
            "app_version": "0.1.0",
            "platform": "windows",
            "capabilities": [],
        })
        created = self.client.post("/api/v1/tasks", json={
            "task_type": "script", "profile": "social_media",
            "prompt": "Prepare a short social video script.", "device_id": device_id,
        })
        task_id = created.json()["id"]
        self.client.post("/api/v1/tasks/claim", json={"device_id": device_id})
        cancelled = self.client.post(f"/api/v1/tasks/{task_id}/cancel")
        self.assertEqual(cancelled.json()["task"]["status"], "cancel_requested")
        acknowledged = self.client.post(f"/api/v1/tasks/{task_id}/complete", json={
            "device_id": device_id, "result": {"summary": "Worker stopped safely."},
        })
        self.assertFalse(acknowledged.json()["completed"])
        self.assertEqual(acknowledged.json()["task"]["status"], "cancelled")

        second = self.client.post("/api/v1/tasks", json={
            "task_type": "script", "profile": "social_media",
            "prompt": "Prepare another short script.", "device_id": device_id,
        })
        second_id = second.json()["id"]
        self.client.post("/api/v1/tasks/claim", json={"device_id": device_id})
        failed = self.client.post(f"/api/v1/tasks/{second_id}/fail", json={
            "device_id": device_id, "error": "No AI provider configured.",
        })
        self.assertTrue(failed.json()["failed"])
        self.assertEqual(failed.json()["task"]["status"], "failed")
        self.assertEqual(failed.json()["task"]["result"]["error"], "No AI provider configured.")


if __name__ == "__main__":
    unittest.main()
