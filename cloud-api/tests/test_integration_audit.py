"""Issue #4 regression audit: Cloud API integratsiya testlari.

Bu fayl faqat sintetik SQLite bazasi, TestClient va generatsiya qilingan
test hisoblari bilan ishlaydi. Real media, Premiere yoki production server
ishlatilmaydi.

Talab: `cloud-api/requirements.txt` o'rnatilgan Python muhiti.

Ishga tushirish (cloud-api ichida):

    python -m pytest tests/test_integration_audit.py -q

`unittest.expectedFailure` bilan belgilangan testlar hozirgi nuqsonni
hujjatlashtiradi. Ular kod tuzatilganda "unexpected success" bo'lib
ko'rinadi va diqqatni tortadi.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from app.core.database import get_db
from app.core.security import digest_token, hash_password, new_opaque_token
from app.core import ratelimit
from app.main import app
from app.models import Base, Subscription, User, UserSession
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

PASSWORD = "Synthetic-pass-2026!"
DEVICE_ID = "studio-0123456789abcdef"
API = "/api/v1"


class IntegrationAuditTests(unittest.TestCase):
    def setUp(self):
        # Rate-limit state is process-wide and keyed by client address, so every
        # test starts from an empty budget instead of inheriting the previous one.
        ratelimit.reset()
        handle, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.engine = create_engine(
            "sqlite+pysqlite:///" + self.db_path,
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

        def override_db():
            db = self.factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        ratelimit.reset()
        self.engine.dispose()
        # Windows'da SQLite fayli hali ochiq bo'lishi mumkin; best-effort cleanup.
        try:
            os.unlink(self.db_path)
        except OSError:
            pass

    # -- yordamchilar -----------------------------------------------------

    def register(self, email: str = "synthetic-a@example.com") -> dict:
        response = self.client.post(
            f"{API}/auth/register",
            json={"email": email, "password": PASSWORD, "display_name": "Synthetic User"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def login(self, email: str = "synthetic-a@example.com") -> str:
        response = self.client.post(
            f"{API}/auth/login", json={"email": email, "password": PASSWORD}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["user"]["id"]

    def register_device(self, device_id: str = DEVICE_ID) -> None:
        response = self.client.post(
            f"{API}/devices/register",
            json={
                "device_id": device_id,
                "app_version": "0.1.0",
                "platform": "Windows",
                "capabilities": ["media-analysis", "premiere-bridge"],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)

    def create_task(self, **overrides) -> dict:
        payload = {
            "task_type": "creative_plan",
            "profile": "wedding",
            "prompt": "Sintetik to'y videosi uchun kreativ reja.",
            "device_id": DEVICE_ID,
            "options": {"source_media_policy": "local_only", "approval_required": True},
        }
        payload.update(overrides)
        response = self.client.post(f"{API}/tasks", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def subscription_count(self) -> int:
        with self.factory() as db:
            return db.scalar(select(func.count()).select_from(Subscription)) or 0

    def seed_user_without_subscription(self, email: str) -> str:
        """Subscription yozuvisiz hisob va bearer sessiya yaratadi (faqat sintetik)."""
        raw = new_opaque_token()
        with self.factory() as db:
            user = User(email=email, password_hash=hash_password(PASSWORD))
            db.add(user)
            db.flush()
            db.add(
                UserSession(
                    user_id=user.id,
                    token_digest=digest_token(raw),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
            db.commit()
        return raw

    # -- autentifikatsiya va sessiya -------------------------------------

    def test_session_cookie_is_httponly_strict_and_scoped(self):
        self.register()
        response = self.client.post(
            f"{API}/auth/login",
            json={"email": "synthetic-a@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertIn("path=/api/v1", cookie)
        # Development muhitida Secure bayrog'i yo'q; production'da bo'lishi shart.
        self.assertNotIn("; secure", cookie)

    def test_me_requires_authentication(self):
        response = self.client.get(f"{API}/auth/me")
        self.assertEqual(response.status_code, 401)

    def test_logout_revokes_the_session(self):
        self.register()
        self.login()
        self.assertEqual(self.client.get(f"{API}/auth/me").status_code, 200)
        self.assertEqual(self.client.post(f"{API}/auth/logout").status_code, 200)
        self.assertEqual(self.client.get(f"{API}/auth/me").status_code, 401)

    def test_desktop_login_bearer_token_works_without_cookie(self):
        self.register()
        response = self.client.post(
            f"{API}/auth/desktop/login",
            json={"email": "synthetic-a@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200, response.text)
        token = response.json()["access_token"]
        self.client.cookies.clear()
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(self.client.get(f"{API}/auth/me", headers=headers).status_code, 200)

    def test_register_returns_development_token_only_outside_production(self):
        body = self.register()
        # Hozirgi xatti-harakat: development'da token ochiladi.
        self.assertIn("development_verification_token", body)

    @unittest.expectedFailure
    def test_register_does_not_leak_token_in_staging(self):
        # auth.py:174-175 - `!= "production"` sharti staging'da ham tokenni ochadi.
        staging = SimpleNamespace(environment="staging")
        with patch("app.api.auth.get_settings", return_value=staging):
            body = self.register()
        self.assertNotIn("development_verification_token", body)

    @unittest.expectedFailure
    def test_login_requires_verified_email(self):
        # auth.py:198-210 - email_verified_at tekshirilmaydi.
        self.register()
        response = self.client.post(
            f"{API}/auth/login",
            json={"email": "synthetic-a@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 403, response.text)

    # -- hisoblar va qurilmalar orasidagi izolyatsiya ---------------------

    def test_other_account_cannot_read_task(self):
        self.register("synthetic-a@example.com")
        self.login("synthetic-a@example.com")
        self.register_device()
        task = self.create_task()

        self.client.cookies.clear()
        self.register("synthetic-b@example.com")
        self.login("synthetic-b@example.com")

        self.assertEqual(self.client.get(f"{API}/tasks/{task['id']}").status_code, 404)
        self.assertEqual(self.client.post(f"{API}/tasks/{task['id']}/cancel").status_code, 404)
        listing = self.client.get(f"{API}/tasks").json()["tasks"]
        self.assertEqual(listing, [])

    def test_other_account_cannot_use_foreign_device(self):
        self.register("synthetic-a@example.com")
        self.login("synthetic-a@example.com")
        self.register_device()

        self.client.cookies.clear()
        self.register("synthetic-b@example.com")
        self.login("synthetic-b@example.com")

        response = self.client.post(
            f"{API}/tasks",
            json={
                "task_type": "creative_plan",
                "profile": "wedding",
                "prompt": "Sintetik",
                "device_id": DEVICE_ID,
                "options": {},
            },
        )
        self.assertEqual(response.status_code, 404, response.text)

    def test_device_listing_is_scoped_to_account(self):
        self.register("synthetic-a@example.com")
        self.login("synthetic-a@example.com")
        self.register_device()

        self.client.cookies.clear()
        self.register("synthetic-b@example.com")
        self.login("synthetic-b@example.com")
        self.assertEqual(self.client.get(f"{API}/devices").json()["devices"], [])

    def test_device_capability_allowlist_is_enforced(self):
        self.register()
        self.login()
        response = self.client.post(
            f"{API}/devices/register",
            json={
                "device_id": DEVICE_ID,
                "app_version": "0.1.0",
                "platform": "Windows",
                "capabilities": ["shell-execution"],
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_device_id_rejects_path_like_values(self):
        self.register()
        self.login()
        for device_id in ("../../etc/passwd", "C:\\Windows\\system32", "device id with space"):
            response = self.client.post(
                f"{API}/devices/register",
                json={
                    "device_id": device_id,
                    "app_version": "0.1.0",
                    "platform": "Windows",
                    "capabilities": [],
                },
            )
            self.assertEqual(response.status_code, 422, device_id)

    # -- metadata himoyasi ------------------------------------------------

    def test_task_rejects_snake_case_file_options(self):
        self.register()
        self.login()
        self.register_device()
        response = self.client.post(
            f"{API}/tasks",
            json={
                "task_type": "creative_plan",
                "profile": "wedding",
                "prompt": "Sintetik",
                "device_id": DEVICE_ID,
                "options": {"file_path": "C:\\Media\\clip.mp4"},
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_task_rejects_absolute_path_in_prompt(self):
        self.register()
        self.login()
        self.register_device()
        for prompt in ("C:\\Media\\clip.mp4", "/Users/alice/clip.mp4", "\\\\server\\share\\a.mp4"):
            response = self.client.post(
                f"{API}/tasks",
                json={
                    "task_type": "creative_plan",
                    "profile": "wedding",
                    "prompt": prompt,
                    "device_id": DEVICE_ID,
                    "options": {},
                },
            )
            self.assertEqual(response.status_code, 422, prompt)

    def test_task_rejects_camel_case_file_options(self):
        self.register()
        self.login()
        self.register_device()
        response = self.client.post(
            f"{API}/tasks",
            json={
                "task_type": "creative_plan",
                "profile": "wedding",
                "prompt": "Sintetik",
                "device_id": DEVICE_ID,
                "options": {"filePath": "IMG_0042.mov"},
            },
        )
        self.assertEqual(response.status_code, 422, response.text)

    def test_task_rejects_relative_path_in_prompt(self):
        self.register()
        self.login()
        self.register_device()
        response = self.client.post(
            f"{API}/tasks",
            json={
                "task_type": "creative_plan",
                "profile": "wedding",
                "prompt": "./projects/wedding/clip.mp4",
                "device_id": DEVICE_ID,
                "options": {},
            },
        )
        self.assertEqual(response.status_code, 422, response.text)

    def test_task_complete_rejects_absolute_path_in_result(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        self.client.post(f"{API}/tasks/claim", json={"device_id": DEVICE_ID})
        response = self.client.post(
            f"{API}/tasks/{task['id']}/complete",
            json={"device_id": DEVICE_ID, "result": {"note": "C:\\Media\\clip.mp4"}},
        )
        self.assertEqual(response.status_code, 422)

    def test_task_complete_rejects_camel_case_result_keys(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        self.client.post(f"{API}/tasks/claim", json={"device_id": DEVICE_ID})
        response = self.client.post(
            f"{API}/tasks/{task['id']}/complete",
            json={"device_id": DEVICE_ID, "result": {"filePath": "IMG_0042.mov"}},
        )
        self.assertEqual(response.status_code, 422, response.text)

    # -- vazifa holati mashinasi -----------------------------------------

    def test_cancel_queued_task_sets_cancelled(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        response = self.client.post(f"{API}/tasks/{task['id']}/cancel")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["cancel_requested"])
        self.assertEqual(body["task"]["status"], "cancelled")

    def test_claim_moves_task_to_running(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        body = self.client.post(f"{API}/tasks/claim", json={"device_id": DEVICE_ID}).json()
        self.assertIsNotNone(body["task"])
        self.assertEqual(body["task"]["id"], task["id"])
        self.assertEqual(body["task"]["status"], "running")

    def test_cancel_running_task_sets_cancel_requested(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        self.client.post(f"{API}/tasks/claim", json={"device_id": DEVICE_ID})
        first = self.client.post(f"{API}/tasks/{task['id']}/cancel").json()
        self.assertEqual(first["task"]["status"], "cancel_requested")

    @unittest.expectedFailure
    def test_cancel_terminal_task_returns_conflict(self):
        # tasks.py:281-287 - terminal holatda ham 200 + cancel_requested: True.
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        self.client.post(f"{API}/tasks/{task['id']}/cancel")
        response = self.client.post(f"{API}/tasks/{task['id']}/cancel")
        self.assertEqual(response.status_code, 409, response.text)

    def test_complete_acknowledges_cancel_request(self):
        self.register()
        self.login()
        self.register_device()
        task = self.create_task()
        self.client.post(f"{API}/tasks/claim", json={"device_id": DEVICE_ID})
        self.client.post(f"{API}/tasks/{task['id']}/cancel")
        body = self.client.post(
            f"{API}/tasks/{task['id']}/complete",
            json={"device_id": DEVICE_ID, "result": {"summary": "Sintetik"}},
        ).json()
        self.assertFalse(body["completed"])
        self.assertEqual(body["task"]["status"], "cancelled")

    # -- litsenziya va GET semantikasi -----------------------------------

    def test_license_catalog_is_public(self):
        response = self.client.get(f"{API}/licenses/catalog")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["maximum_slots"], 12)

    @unittest.expectedFailure
    def test_get_license_does_not_write_to_database(self):
        # licenses.py:19-27,47-54 - GET /licenses/me Subscription yaratadi.
        token = self.seed_user_without_subscription("synthetic-c@example.com")
        before = self.subscription_count()
        response = self.client.get(
            f"{API}/licenses/me", headers={"Authorization": "Bearer " + token}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.subscription_count(), before)

    def test_license_selection_is_validated(self):
        self.register()
        self.login()
        response = self.client.put(
            f"{API}/licenses/me",
            json={
                "selected_features": [
                    "media_analyzer",
                    "scene_intelligence",
                    "synchronization",
                    "audio_engine",
                ]
            },
        )
        self.assertEqual(response.status_code, 422)

    # -- rate limiting va umumiy API yuzasi -------------------------------

    def test_repeated_login_failures_are_rate_limited(self):
        # docs/cloud-connector-api-contract.md:44 rate limit talab qiladi.
        self.register()
        responses = [
            self.client.post(
                f"{API}/auth/login",
                json={"email": "synthetic-a@example.com", "password": "wrong-password"},
            )
            for _ in range(12)
        ]
        statuses = [response.status_code for response in responses]
        self.assertIn(429, statuses)
        limited = next(response for response in responses if response.status_code == 429)
        self.assertGreaterEqual(int(limited.headers["retry-after"]), 1)
        # 5 failed checks are allowed, the 6th is rejected before password hashing.
        self.assertEqual(statuses[:5], [401] * 5)
        self.assertEqual(statuses[5], 429)

    def test_successful_login_clears_failed_attempts(self):
        self.register()
        wrong = {"email": "synthetic-a@example.com", "password": "wrong-password"}
        for _ in range(4):
            self.assertEqual(self.client.post(f"{API}/auth/login", json=wrong).status_code, 401)
        self.login()
        for _ in range(4):
            self.assertEqual(self.client.post(f"{API}/auth/login", json=wrong).status_code, 401)

    def test_failed_logins_for_one_account_do_not_block_another(self):
        self.register("synthetic-a@example.com")
        self.register("synthetic-b@example.com")
        wrong = {"email": "synthetic-a@example.com", "password": "wrong-password"}
        for _ in range(6):
            self.client.post(f"{API}/auth/login", json=wrong)
        response = self.client.post(
            f"{API}/auth/login",
            json={"email": "synthetic-b@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_health_endpoint_is_public_and_minimal(self):
        response = self.client.get(f"{API}/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(set(body), {"status", "service", "version"})

    def test_api_exposes_no_media_upload_route(self):
        # `app.routes` yangi FastAPI versiyalarida router wrapper'lari ham
        # qaytaradi; OpenAPI sxemasi esa faqat real yo'llarni beradi.
        paths = set(app.openapi()["paths"])
        for path in paths:
            self.assertNotIn("upload", path.lower())
            self.assertNotIn("media", path.lower())


if __name__ == "__main__":
    unittest.main()
