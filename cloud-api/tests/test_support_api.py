import os
import tempfile
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.models import AdminAuditEvent, Base, User


class SupportApiTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.engine = create_engine("sqlite+pysqlite:///" + self.path, connect_args={"check_same_thread": False})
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
        os.unlink(self.path)

    def register_login(self, email, role="user"):
        result = self.client.post("/api/v1/auth/register", json={
            "email": email, "password": "Long-unique-password-2026!", "display_name": "Support test"
        })
        self.assertEqual(result.status_code, 201, result.text)
        token = result.json()["development_verification_token"]
        self.assertEqual(self.client.post("/api/v1/auth/verify-email", json={"token": token}).status_code, 200)
        with self.Factory() as db:
            user = db.scalar(select(User).where(User.email == email))
            user.role = role
            db.commit()
        login = self.client.post("/api/v1/auth/login", json={"email": email, "password": "Long-unique-password-2026!"})
        self.assertEqual(login.status_code, 200, login.text)

    def test_customer_can_create_and_read_own_conversation(self):
        self.register_login("customer@example.com")
        created = self.client.post("/api/v1/support/conversations", json={
            "subject": "Desktop ishga tushmayapti", "message": "Ilova ochilganda xatolik chiqmoqda."
        })
        self.assertEqual(created.status_code, 201, created.text)
        cid = created.json()["id"]
        messages = self.client.get(f"/api/v1/support/conversations/{cid}/messages")
        self.assertEqual(messages.status_code, 200, messages.text)
        self.assertEqual(len(messages.json()["messages"]), 1)


    def test_blank_support_subject_and_message_are_rejected(self):
        self.register_login("blank-support@example.com")
        blank_subject = self.client.post("/api/v1/support/conversations", json={"subject": "   ", "message": "Valid message"})
        blank_message = self.client.post("/api/v1/support/conversations", json={"subject": "Valid subject", "message": "   "})
        self.assertEqual(blank_subject.status_code, 422)
        self.assertEqual(blank_message.status_code, 422)

    def test_customer_cannot_read_another_users_conversation(self):
        self.register_login("first@example.com")
        created = self.client.post("/api/v1/support/conversations", json={"subject": "My issue", "message": "Help"})
        cid = created.json()["id"]
        self.client.post("/api/v1/auth/logout")
        self.register_login("second@example.com")
        denied = self.client.get(f"/api/v1/support/conversations/{cid}/messages")
        self.assertEqual(denied.status_code, 404)

    def test_owner_can_reply_and_change_status(self):
        self.register_login("customer2@example.com")
        created = self.client.post("/api/v1/support/conversations", json={"subject": "Bridge help", "message": "Bridge ishlamayapti"})
        cid = created.json()["id"]
        self.client.post("/api/v1/auth/logout")
        self.register_login("owner@example.com", role="admin")
        reply = self.client.post(f"/api/v1/support/conversations/{cid}/messages", json={"body": "Muammoni tekshiryapmiz."})
        self.assertEqual(reply.status_code, 201, reply.text)
        status = self.client.patch(f"/api/v1/support/conversations/{cid}/status", json={"status": "resolved"})
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json()["status"], "resolved")


    def test_staff_can_reply_and_change_status(self):
        self.register_login("customer-staff-test@example.com")
        created = self.client.post("/api/v1/support/conversations", json={
            "subject": "Desktop help", "message": "Ilova ochilmayapti"
        })
        cid = created.json()["id"]
        self.client.post("/api/v1/auth/logout")
        self.register_login("staff-support@example.com", role="staff")
        inbox = self.client.get("/api/v1/support/conversations")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        self.assertEqual(inbox.json()["total"], 1)
        messages = self.client.get(f"/api/v1/support/conversations/{cid}/messages")
        self.assertEqual(messages.status_code, 200, messages.text)
        reply = self.client.post(
            f"/api/v1/support/conversations/{cid}/messages",
            json={"body": "Murojaatingiz qabul qilindi."},
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        status = self.client.patch(
            f"/api/v1/support/conversations/{cid}/status",
            json={"status": "resolved"},
        )
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json()["status"], "resolved")
        with self.Factory() as db:
            staff_id = db.scalar(select(User.id).where(User.email == "staff-support@example.com"))
            actions = set(db.scalars(
                select(AdminAuditEvent.action).where(AdminAuditEvent.actor_user_id == staff_id)
            ).all())
        self.assertTrue({
            "admin.support.inbox.read",
            "admin.support.messages.read",
            "admin.support.reply",
            "admin.support.status.update",
        }.issubset(actions))


    def test_unverified_staff_cannot_access_support_inbox(self):
        self.register_login("unverified-support-staff@example.com", role="staff")
        with self.Factory() as db:
            user = db.scalar(select(User).where(User.email == "unverified-support-staff@example.com"))
            user.email_verified_at = None
            db.commit()
        response = self.client.get("/api/v1/support/conversations")
        self.assertEqual(response.status_code, 403)

    def test_customer_inbox_is_scoped_to_the_authenticated_user(self):
        self.register_login("support-owner-one@example.com")
        first = self.client.post("/api/v1/support/conversations", json={
            "subject": "Birinchi murojaat", "message": "Birinchi xabar"
        })
        self.assertEqual(first.status_code, 201, first.text)
        self.client.post("/api/v1/auth/logout")
        self.register_login("support-owner-two@example.com")
        second = self.client.post("/api/v1/support/conversations", json={
            "subject": "Ikkinchi murojaat", "message": "Ikkinchi xabar"
        })
        self.assertEqual(second.status_code, 201, second.text)
        inbox = self.client.get("/api/v1/support/conversations")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        self.assertEqual(inbox.json()["total"], 1)
        self.assertEqual(inbox.json()["conversations"][0]["id"], second.json()["id"])


    def test_desktop_diagnostics_are_private_and_visible_to_staff(self):
        self.register_login("desktop-user@example.com")
        payload = {
            "app_version": "0.0.1",
            "platform": "windows",
            "error_code": "PROJECT_CREATE_FAILED",
            "safe_message": "Loyiha yaratish jarayonida xatolik yuz berdi.",
            "action": "project_create",
            "fingerprint": "a" * 64,
        }
        accepted = self.client.post("/api/v1/diagnostics/report", json=payload)
        self.assertEqual(accepted.status_code, 201, accepted.text)
        self.client.post("/api/v1/auth/logout")
        self.register_login("diagnostics-staff@example.com", role="admin")
        inbox = self.client.get("/api/v1/admin/errors")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        self.assertEqual(inbox.json()["total"], 1)
        self.assertEqual(inbox.json()["reports"][0]["error_code"], "PROJECT_CREATE_FAILED")

    def test_desktop_diagnostics_reject_local_paths(self):
        self.register_login("desktop-private@example.com")
        payload = {
            "app_version": "0.0.1",
            "platform": "windows",
            "error_code": "PROJECT_CREATE_FAILED",
            "safe_message": "C:\\Users\\Private\\Videos",
            "action": "project_create",
            "fingerprint": "b" * 64,
        }
        rejected = self.client.post("/api/v1/diagnostics/report", json=payload)
        self.assertEqual(rejected.status_code, 422)


if __name__ == "__main__":
    unittest.main()
