import unittest
from datetime import datetime, timedelta, timezone
from tempfile import NamedTemporaryFile
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.core.database import get_db
from app.core.security import digest_token
from app.models import Base, UserSession

class AuthApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.engine = create_engine("sqlite+pysqlite:///" + self.tmp.name, connect_args={"check_same_thread": False})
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
        import os
        os.unlink(self.tmp.name)

    def register(self, email="alpha@example.com"):
        return self.client.post("/api/v1/auth/register", json={
            "email": email, "password": "Long-unique-password-2026!",
            "display_name": "Test Alpha"
        })

    def login(self, email="alpha@example.com"):
        return self.client.post("/api/v1/auth/login", json={
            "email": email, "password": "Long-unique-password-2026!"
        })

    def test_register_verify_login_me_logout_cookie(self):
        registered = self.register()
        self.assertEqual(registered.status_code, 201, registered.text)
        body = registered.json()
        self.assertEqual(body["user"]["email"], "alpha@example.com")
        self.assertTrue(body["email_verification"]["required"])
        verified = self.client.post("/api/v1/auth/verify-email", json={
            "token": body["development_verification_token"]
        })
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertTrue(verified.json()["verified"])
        logged = self.login()
        self.assertEqual(logged.status_code, 200, logged.text)
        self.assertTrue(logged.json()["authenticated"])
        self.assertNotIn("access_token", logged.json())
        cookie_header = logged.headers.get("set-cookie", "").lower()
        self.assertIn("httponly", cookie_header)
        self.assertIn("samesite=strict", cookie_header)
        raw = self.client.cookies.get("vanta_session")
        self.assertTrue(raw)
        with self.Factory() as db:
            saved = db.scalar(select(UserSession))
            self.assertEqual(saved.token_digest, digest_token(raw))
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/auth/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_duplicate_email_rejected(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.register().status_code, 409)

    def test_production_registration_requires_correct_beta_invite_code(self):
        from app.core.config import Settings
        from app.api import auth

        production_settings = Settings(
            environment="production",
            beta_invite_code="a-long-private-beta-invite-code-2026",
        )
        original = auth.get_settings
        auth.get_settings = lambda: production_settings
        try:
            denied = self.client.post("/api/v1/auth/register", json={
                "email": "blocked@example.com",
                "password": "Long-unique-password-2026!",
            })
            self.assertEqual(denied.status_code, 403)
            accepted = self.client.post("/api/v1/auth/register", json={
                "email": "invited@example.com",
                "password": "Long-unique-password-2026!",
                "invite_code": "a-long-private-beta-invite-code-2026",
            })
            self.assertEqual(accepted.status_code, 201, accepted.text)
            accepted_body = accepted.json()
            self.assertFalse(accepted_body["email_verification"]["required"])
            self.assertEqual(accepted_body["email_verification"]["delivery"], "invite_code")
            self.assertFalse(accepted_body["user"]["email_verified"])
            self.assertNotIn("development_verification_token", accepted_body)
        finally:
            auth.get_settings = original

    def test_wrong_password_rejected(self):
        self.register()
        result = self.client.post("/api/v1/auth/login", json={
            "email": "alpha@example.com", "password": "Wrong-password-2026!"
        })
        self.assertEqual(result.status_code, 401)

    def test_expired_session_rejected(self):
        self.register()
        self.login()
        with self.Factory() as db:
            session = db.scalar(select(UserSession))
            session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_verification_token_is_single_use(self):
        response = self.register()
        token = response.json()["development_verification_token"]
        self.assertEqual(self.client.post("/api/v1/auth/verify-email", json={"token": token}).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/auth/verify-email", json={"token": token}).status_code, 400)

    def test_license_selection_is_persisted_and_limited_to_three(self):
        self.register()
        self.login()
        initial = self.client.get("/api/v1/licenses/me")
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json()["slot_limit"], 3)
        chosen = ["audio_engine", "motion_engine", "text_engine"]
        saved = self.client.put("/api/v1/licenses/me", json={"selected_features": chosen})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(set(saved.json()["selected_features"]), set(chosen))
        loaded = self.client.get("/api/v1/licenses/me")
        self.assertEqual(set(loaded.json()["selected_features"]), set(chosen))
        rejected = self.client.put("/api/v1/licenses/me", json={
            "selected_features": chosen + ["media_analyzer"]
        })
        self.assertEqual(rejected.status_code, 422)

    def test_license_selection_requires_authentication(self):
        result = self.client.get("/api/v1/licenses/me")
        self.assertEqual(result.status_code, 401)

    def test_license_selection_is_isolated_per_user(self):
        self.register("alpha@example.com")
        self.login("alpha@example.com")
        self.client.put("/api/v1/licenses/me", json={"selected_features": ["audio_engine"]})
        self.client.post("/api/v1/auth/logout")
        self.register("beta@example.com")
        self.login("beta@example.com")
        second_license = self.client.get("/api/v1/licenses/me")
        self.assertEqual(second_license.json()["selected_features"], [])

    def test_google_status_is_visible_and_disabled_without_credentials(self):
        status = self.client.get("/api/v1/auth/google/status")
        self.assertEqual(status.status_code, 200)
        self.assertFalse(status.json()["enabled"])
        unavailable = self.client.get("/api/v1/auth/google/login")
        self.assertEqual(unavailable.status_code, 503)

    def test_google_subject_is_unique_and_optional(self):
        from app.models import User
        with self.Factory() as db:
            columns = {column["name"] for column in __import__("sqlalchemy").inspect(self.engine).get_columns("users")}
            self.assertIn("google_subject", columns)
            first = User(email="one@example.com", password_hash="test", google_subject="google-sub-1")
            second = User(email="two@example.com", password_hash="test", google_subject="google-sub-2")
            db.add_all([first, second])
            db.commit()
            self.assertEqual(db.scalar(select(User).where(User.google_subject == "google-sub-1")).email, "one@example.com")
if __name__ == "__main__":
    unittest.main()
