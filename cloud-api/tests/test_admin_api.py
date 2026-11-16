import os
import tempfile
import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.models import AdminAuditEvent, Base, CloudTask, Device, Subscription, User


class AdminApiTests(unittest.TestCase):
    def setUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.engine = create_engine(
            "sqlite+pysqlite:///" + self.db_path,
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.Factory = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

        def override_db():
            db = self.Factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        os.unlink(self.db_path)

    def register(self, email: str, *, role: str = "user", verify: bool = True) -> str:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "Long-unique-password-2026!",
                "display_name": "Admin API Test",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        if verify:
            verified = self.client.post(
                "/api/v1/auth/verify-email",
                json={"token": body["development_verification_token"]},
            )
            self.assertEqual(verified.status_code, 200, verified.text)
        with self.Factory() as db:
            user = db.scalar(select(User).where(User.email == email))
            user.role = role
            if not verify:
                user.email_verified_at = None
            db.commit()
            return user.id

    def login(self, email: str) -> None:
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Long-unique-password-2026!"},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_admin_api_requires_authentication(self):
        self.assertEqual(self.client.get("/api/v1/admin/overview").status_code, 401)

    def test_regular_user_cannot_access_staff_api(self):
        self.register("customer@example.com")
        self.login("customer@example.com")
        response = self.client.get("/api/v1/admin/overview")
        self.assertEqual(response.status_code, 403)


    def test_verified_staff_can_access_staff_api(self):
        self.register("staff@example.com", role="staff")
        self.login("staff@example.com")
        response = self.client.get("/api/v1/admin/overview")
        self.assertEqual(response.status_code, 200)

    def test_unverified_staff_cannot_access_staff_api(self):
        self.register("unverified-staff@example.com", role="staff", verify=False)
        self.login("unverified-staff@example.com")
        response = self.client.get("/api/v1/admin/overview")
        self.assertEqual(response.status_code, 403)

    def test_registration_cannot_assign_staff_role(self):
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": "self-promote@example.com",
                "password": "Long-unique-password-2026!",
                "display_name": "Self Promote",
                "role": "admin",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_owner_can_read_overview_and_metadata_inventories(self):
        owner_id = self.register("owner@example.com", role="admin")
        self.login("owner@example.com")
        with self.Factory() as db:
            customer = User(
                email="private-customer@example.com",
                password_hash="not-returned",
                display_name="Private Customer",
                email_verified_at=datetime.now(timezone.utc),
            )
            db.add(customer)
            db.flush()
            db.add(
                Subscription(
                    user_id=customer.id,
                    status="active",
                    plan_code="creator",
                    addon_count=1,
                )
            )
            device = Device(
                user_id=customer.id,
                device_key="desktop-private-0001",
                app_version="0.1.0",
                platform="windows",
                capabilities=["media-analysis"],
                state="ready",
            )
            db.add(device)
            db.flush()
            db.add(
                CloudTask(
                    user_id=customer.id,
                    device_id=device.id,
                    task_type="media_analysis",
                    profile="commercial",
                    prompt="PRIVATE USER PROMPT",
                    options={"private": "option"},
                    result={"private": "result"},
                    status="completed",
                )
            )
            db.commit()

        overview = self.client.get("/api/v1/admin/overview")
        self.assertEqual(overview.status_code, 200, overview.text)
        self.assertEqual(overview.json()["users"]["staff"], 1)
        self.assertEqual(overview.json()["tasks"]["completed"], 1)

        users = self.client.get("/api/v1/admin/users?search=private-customer")
        self.assertEqual(users.status_code, 200, users.text)
        self.assertEqual(users.json()["total"], 1)
        self.assertNotIn("password_hash", users.json()["users"][0])

        devices = self.client.get("/api/v1/admin/devices")
        self.assertEqual(devices.status_code, 200, devices.text)
        self.assertEqual(devices.json()["devices"][0]["device_id"], "desktop-private-0001")

        tasks = self.client.get("/api/v1/admin/tasks")
        self.assertEqual(tasks.status_code, 200, tasks.text)
        task = tasks.json()["tasks"][0]
        self.assertEqual(task["status"], "completed")
        self.assertNotIn("prompt", task)
        self.assertNotIn("options", task)
        self.assertNotIn("result", task)

        subscriptions = self.client.get("/api/v1/admin/subscriptions")
        self.assertEqual(subscriptions.status_code, 200, subscriptions.text)
        self.assertEqual(subscriptions.json()["subscriptions"][0]["plan_code"], "creator")

        audit = self.client.get("/api/v1/admin/audit")
        self.assertEqual(audit.status_code, 200, audit.text)
        self.assertGreaterEqual(audit.json()["total"], 5)
        self.assertTrue(all(event["actor_user_id"] == owner_id for event in audit.json()["events"]))

        with self.Factory() as db:
            events = db.scalars(select(AdminAuditEvent)).all()
            self.assertGreaterEqual(len(events), 6)


    def test_owner_user_inventory_search_and_pagination(self):
        self.register("owner-users@example.com", role="admin")
        self.login("owner-users@example.com")
        self.register("creator-one@example.com")
        self.register("creator-two@example.com")
        self.register("unrelated@example.net")

        response = self.client.get(
            "/api/v1/admin/users?search=creator-&limit=1&offset=1"
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["limit"], 1)
        self.assertEqual(payload["offset"], 1)
        self.assertEqual(len(payload["users"]), 1)
        self.assertIn("creator-", payload["users"][0]["email"])
        self.assertEqual(
            set(payload["users"][0]),
            {"id", "email", "display_name", "role", "is_active", "email_verified", "created_at"},
        )
        self.assertNotIn("password_hash", payload["users"][0])

    def test_unverified_owner_cannot_read_user_inventory(self):
        self.register("unverified-owner@example.com", role="admin", verify=False)
        self.login("unverified-owner@example.com")
        response = self.client.get("/api/v1/admin/users")
        self.assertEqual(response.status_code, 403)

    def test_staff_can_read_user_inventory(self):
        self.register("staff-users@example.com", role="staff")
        self.login("staff-users@example.com")
        response = self.client.get("/api/v1/admin/users")
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
