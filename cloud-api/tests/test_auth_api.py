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
    def test_google_oauth_new_account_requires_signed_beta_invite_handoff(self):
        from app.api import auth
        from app.core.config import Settings
        from fastapi.responses import RedirectResponse
        from sqlalchemy import select
        from app.models import User

        production = Settings(
            environment="production",
            beta_invite_code="a-long-private-beta-invite-code-2026",
            google_client_id="client-id",
            google_client_secret="client-secret",
        )

        class FakeGoogleClient:
            async def authorize_redirect(self, request, redirect_uri):
                return RedirectResponse("https://accounts.google.com/mock?state=test")

            async def authorize_access_token(self, request):
                return {"userinfo": {
                    "email": "oauth-invited@example.com",
                    "sub": "google-subject-123",
                    "email_verified": True,
                    "name": "OAuth Invited",
                }}

        original_settings = auth.get_settings
        original_client = auth._google_client
        auth.get_settings = lambda: production
        auth._google_client = lambda: FakeGoogleClient()
        try:
            invalid = self.client.post("/api/v1/auth/google/login", json={
                "invite_code": "wrong-private-code"
            })
            self.assertEqual(invalid.status_code, 403)

            denied = self.client.get("/api/v1/auth/google/callback")
            self.assertEqual(denied.status_code, 403)

            started = self.client.post("/api/v1/auth/google/login", json={
                "invite_code": "a-long-private-beta-invite-code-2026"
            })
            self.assertEqual(started.status_code, 200, started.text)
            self.assertIn("authorization_url", started.json())
            session_cookie = self.client.cookies.get("session")
            self.assertTrue(session_cookie)
            self.assertNotIn("a-long-private-beta-invite-code-2026", session_cookie)

            completed = self.client.get("/api/v1/auth/google/callback", follow_redirects=False)
            self.assertEqual(completed.status_code, 303, completed.text)
            with self.Factory() as db:
                user = db.scalar(select(User).where(User.email == "oauth-invited@example.com"))
                self.assertIsNotNone(user)
                self.assertEqual(user.google_subject, "google-subject-123")
        finally:
            auth.get_settings = original_settings
            auth._google_client = original_client


    def test_auth_rate_limit_blocks_after_configured_attempts(self):
        from fastapi import HTTPException
        from app.core.rate_limit import enforce_auth_rate_limit

        with self.Factory() as db:
            enforce_auth_rate_limit(
                db, "unit_test_login", "person@example.com",
                limit=2, window_seconds=900,
            )
            enforce_auth_rate_limit(
                db, "unit_test_login", "person@example.com",
                limit=2, window_seconds=900,
            )
            with self.assertRaises(HTTPException) as raised:
                enforce_auth_rate_limit(
                    db, "unit_test_login", "person@example.com",
                    limit=2, window_seconds=900,
                )
            self.assertEqual(raised.exception.status_code, 429)
            self.assertEqual(raised.exception.headers["Retry-After"], "900")

    def test_auth_rate_limit_prunes_expired_rows(self):
        from app.core.rate_limit import _digest, enforce_auth_rate_limit
        from app.models import AuthRateLimit

        with self.Factory() as db:
            db.add(AuthRateLimit(
                key_hash=_digest("expired:subject:old@example.com"),
                window_started_at=datetime.now(timezone.utc) - timedelta(days=2),
                request_count=3,
            ))
            db.commit()
            enforce_auth_rate_limit(
                db, "unit_test_cleanup", "fresh@example.com",
                limit=2, window_seconds=900,
            )
            self.assertIsNone(db.get(
                AuthRateLimit, _digest("expired:subject:old@example.com")
            ))


if __name__ == "__main__":
    unittest.main()
