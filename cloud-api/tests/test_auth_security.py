import pytest
from fastapi import Response

from app.api import auth
from app.core.config import Settings
from app.core.security import hash_password, verify_password


def test_password_hash_verifies_only_correct_password():
    password_hash = hash_password("correct-horse-battery")
    assert verify_password(password_hash, "correct-horse-battery") is True
    assert verify_password(password_hash, "wrong-password") is False


def test_session_cookie_is_secure_in_production(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(environment="production"))
    response = Response()
    auth._set_session_cookie(response, "opaque-test-session")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1" in cookie


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_secret_key": "short"},
        {"database_url": None},
        {"beta_invite_code": "too-short"},
        {"frontend_base_url": "http://studio.example.test"},
        {"cors_origins": ["http://studio.example.test"]},
        {"google_client_id": "client-id-only"},
        {
            "google_client_id": "client-id",
            "google_client_secret": "client-secret",
            "google_redirect_uri": "http://studio.example.test/callback",
        },
    ],
)
def test_production_startup_rejects_unsafe_configuration(monkeypatch, overrides):
    from app import main

    values = {
        "environment": "production",
        "database_url": "postgresql+psycopg://test:test@localhost/studio_ai",
        "session_secret_key": "a" * 48,
        "beta_invite_code": "b" * 40,
        "frontend_base_url": "https://studio.example.test",
        "cors_origins": ["https://studio.example.test"],
        "google_redirect_uri": "https://api.example.test/api/v1/auth/google/callback",
    }
    values.update(overrides)
    monkeypatch.setattr(main, "settings", Settings(**values))
    monkeypatch.setattr(main, "initialize_development_schema", lambda: None)
    with pytest.raises(RuntimeError):
        main.startup()


def test_production_startup_accepts_secure_configuration(monkeypatch):
    from app import main

    monkeypatch.setattr(
        main,
        "settings",
        Settings(
            environment="production",
            database_url="postgresql+psycopg://test:test@localhost/studio_ai",
            session_secret_key="s" * 48,
            beta_invite_code="b" * 40,
            frontend_base_url="https://studio.example.test",
            cors_origins=["https://studio.example.test"],
            google_client_id="client-id",
            google_client_secret="client-secret",
            google_redirect_uri="https://api.example.test/api/v1/auth/google/callback",
        ),
    )
    monkeypatch.setattr(main, "initialize_development_schema", lambda: None)
    main.startup()
