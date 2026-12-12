"""Integration tests for Studio AI Cloud API using FastAPI TestClient & SQLite."""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
import json
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient


def _generate_ed25519_pem() -> str:
    key = Ed25519PrivateKey.generate()
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


def _decode_claims(raw_token: str) -> dict:
    envelope = json.loads(raw_token)
    b64_payload = envelope["payload"]
    padded = b64_payload + "=" * (-len(b64_payload) % 4)
    return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))


@pytest.fixture
def cloud_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "cloud_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("STUDIO_AI_SESSION_SECRET", "test-session-secret")
    monkeypatch.setenv("STUDIO_AI_WEBHOOK_SECRET", "test-webhook-secret")
    monkeypatch.setenv("STUDIO_AI_DEV_RETURN_TOKENS", "true")
    monkeypatch.setenv("STUDIO_AI_ED25519_PRIVATE_PEM", _generate_ed25519_pem())
    monkeypatch.setenv("STUDIO_AI_ED25519_KEY_ID", "cloud-test-1")
    monkeypatch.setenv("CLICK_SERVICE_ID", "101")
    monkeypatch.setenv("CLICK_MERCHANT_ID", "202")
    monkeypatch.setenv("CLICK_SECRET_KEY", "click-test-secret")
    monkeypatch.setenv("PAYME_MERCHANT_ID", "payme-merch-1")
    monkeypatch.setenv("PAYME_MERCHANT_KEY", "payme-test-key")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_secret")

    cloud_root = Path(__file__).resolve().parents[1]
    if str(cloud_root) not in sys.path:
        sys.path.insert(0, str(cloud_root))
    for mod in list(sys.modules):
        if mod == "app" or mod.startswith("app."):
            sys.modules.pop(mod)

    main_mod = importlib.import_module("app.main")
    client = TestClient(main_mod.app)
    return client, main_mod


def test_auth_trial_recovery_and_logout_flow(cloud_client) -> None:
    client, _main = cloud_client
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "user@karimov.uz",
            "full_name": "Aziz Karimov",
            "password": "StrongPassword123",
        },
    )
    assert reg.status_code == 200
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Email verification flow
    req_verify = client.post("/api/v1/auth/verify-email/request", headers=headers)
    assert req_verify.status_code == 200
    vtoken = req_verify.json()["verification_token"]
    verified = client.post("/api/v1/auth/verify-email", json={"token": vtoken})
    assert verified.status_code == 200
    assert verified.json()["email_verified"] is True

    # 3-day trial claim (only once per account)
    trial1 = client.post(
        "/api/v1/licenses/trial/claim",
        headers=headers,
        json={"device_id": "DESKTOP-WORKSTATION-1"},
    )
    assert trial1.status_code == 200
    assert trial1.json()["trial_days"] == 3
    assert _decode_claims(trial1.json()["token"])["max_slots"] == 3

    trial2 = client.post(
        "/api/v1/licenses/trial/claim",
        headers=headers,
        json={"device_id": "DESKTOP-WORKSTATION-2"},
    )
    assert trial2.status_code == 409

    # Forgot + reset password + logout
    forgot = client.post("/api/v1/auth/password/forgot", json={"email": "user@karimov.uz"})
    assert forgot.status_code == 200
    rtoken = forgot.json()["reset_token"]
    reset = client.post(
        "/api/v1/auth/password/reset",
        json={"token": rtoken, "new_password": "UpdatedPassword456"},
    )
    assert reset.status_code == 200

    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_subscription_slots_carryover_webhook_and_owner_rbac(cloud_client) -> None:
    client, main_mod = cloud_client
    cust = client.post(
        "/api/v1/auth/register",
        json={"email": "editor@studio.uz", "full_name": "Editor One", "password": "Password123!"},
    ).json()
    cust_headers = {"Authorization": f"Bearer {cust['access_token']}"}
    cust_id = cust["account"]["account_id"]

    owner_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@studio.uz",
            "full_name": "Karimov Owner",
            "password": "OwnerPass123!",
        },
    ).json()
    owner_id = owner_reg["account"]["account_id"]
    owner_headers = {"Authorization": f"Bearer {owner_reg['access_token']}"}

    # Promote owner directly in DB bootstrap, verify customer cannot access admin routes
    with main_mod.SessionFactory() as db:
        row = db.get(main_mod.AccountRow, owner_id)
        row.role = "owner"
        db.commit()

    assert client.get("/api/v1/admin/subscriptions", headers=cust_headers).status_code == 403

    # Owner creates $19 yearly subscription with 1 add-on pack (6 slots)
    created = client.post(
        "/api/v1/admin/subscriptions",
        headers=owner_headers,
        json={
            "account_id": cust_id,
            "plan": "yearly",
            "days": 365,
            "max_devices": 2,
            "addon_packs": 1,
            "ai_credits": 150,
            "payment_reference": "PAY-19USD-001",
        },
    )
    assert created.status_code == 200
    sub_id = created.json()["subscription_id"]
    act_key = created.json()["activation_key"]

    # Feature selection enforces max_slots=6
    too_many = [item["id"] for item in main_mod.CAPABILITY_CATALOG[:7]]
    assert (
        client.put(
            "/api/v1/me/entitlements/selection",
            headers=cust_headers,
            json={"features": too_many},
        ).status_code
        == 400
    )
    ok_pick = [item["id"] for item in main_mod.CAPABILITY_CATALOG[:4]]
    assert (
        client.put(
            "/api/v1/me/entitlements/selection",
            headers=cust_headers,
            json={"features": ok_pick},
        ).status_code
        == 200
    )

    # Activate device + HMAC payment webhook carry-over credits
    act = client.post(
        "/api/v1/licenses/activate",
        headers=cust_headers,
        json={"activation_key": act_key, "device_id": "WIN11-EDIT-BOX-01"},
    )
    assert act.status_code == 200
    assert _decode_claims(act.json()["token"])["max_slots"] == 6

    webhook_payload = json.dumps(
        {"event_id": "evt_100", "account_id": cust_id, "amount_usd": 19, "credits": 200}
    ).encode("utf-8")
    sig = hmac.new(b"test-webhook-secret", webhook_payload, hashlib.sha256).hexdigest()
    hook1 = client.post(
        "/api/v1/webhooks/payments/stripe",
        content=webhook_payload,
        headers={"X-Webhook-Signature": sig, "Content-Type": "application/json"},
    )
    assert hook1.status_code == 200
    assert hook1.json()["credits_carried_over"] is True

    # Idempotent replay does not double credits
    hook2 = client.post(
        "/api/v1/webhooks/payments/stripe",
        content=webhook_payload,
        headers={"X-Webhook-Signature": sig, "Content-Type": "application/json"},
    )
    assert hook2.json()["idempotent"] is True

    sub_view = client.get("/api/v1/me/subscription", headers=cust_headers).json()["subscription"]
    assert sub_view["ai_credits_remaining"] == 350

    # Owner publishes release and verifies /releases/latest
    rel = client.post(
        "/api/v1/admin/releases",
        headers=owner_headers,
        json={
            "channel": "stable",
            "version": "1.0.1",
            "download_url": "https://cdn.karimov.uz/StudioAI-Setup-1.0.1.exe",
            "sha256": "a" * 64,
            "size_bytes": 42000000,
        },
    )
    assert rel.status_code == 200
    latest = client.get("/api/v1/releases/latest").json()
    assert latest["version"] == "1.0.1"
    assert latest["sha256"] == "a" * 64

    # Key rotation + staff promotion
    rotated = client.post(
        f"/api/v1/admin/subscriptions/{sub_id}/rotate-key",
        headers=owner_headers,
    )
    assert rotated.status_code == 200
    assert rotated.json()["activation_key"].startswith("KP-")

    promoted = client.post(
        "/api/v1/admin/staff/role",
        headers=owner_headers,
        json={"account_id": cust_id, "role": "staff"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "staff"

    # Reject unsafe javascript: release URL
    bad_rel = client.post(
        "/api/v1/admin/releases",
        headers=owner_headers,
        json={
            "channel": "stable",
            "version": "1.0.2",
            "download_url": "javascript:alert(1)",
            "sha256": "b" * 64,
            "size_bytes": 100,
        },
    )
    assert bad_rel.status_code == 400


def test_billing_providers_and_signed_webhooks(cloud_client) -> None:
    client, _main = cloud_client
    providers = client.get("/api/v1/billing/providers").json()
    ids = {p["id"]: p["configured"] for p in providers["providers"]}
    assert ids == {"click": True, "payme": True, "stripe": True}

    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "buyer@studio.uz", "full_name": "Buyer", "password": "Password123!"},
    ).json()
    acc_id = reg["account"]["account_id"]

    # Click prepare & complete
    sign_time = "2026-12-11 12:00:00"
    prep_sign = hashlib.md5(
        f"777101click-test-secret{acc_id}2400000{sign_time}".encode()
    ).hexdigest()
    prep = client.post(
        "/api/v1/webhooks/click/prepare",
        data={
            "click_trans_id": "777",
            "service_id": "101",
            "merchant_trans_id": acc_id,
            "amount": "240000",
            "action": "0",
            "sign_time": sign_time,
            "sign_string": prep_sign,
        },
    ).json()
    assert prep["error"] == 0
    bad_prep = client.post(
        "/api/v1/webhooks/click/prepare",
        data={"click_trans_id": "777", "action": "0", "sign_string": "bad"},
    ).json()
    assert bad_prep["error"] == -1

    prep_id = str(prep["merchant_prepare_id"])
    comp_sign = hashlib.md5(
        f"777101click-test-secret{acc_id}{prep_id}2400001{sign_time}".encode()
    ).hexdigest()
    comp = client.post(
        "/api/v1/webhooks/click/complete",
        data={
            "click_trans_id": "777",
            "service_id": "101",
            "merchant_trans_id": acc_id,
            "merchant_prepare_id": prep_id,
            "amount": "240000",
            "action": "1",
            "error": "0",
            "sign_time": sign_time,
            "sign_string": comp_sign,
        },
    ).json()
    assert comp["error"] == 0

    # Payme Basic auth
    unauth = client.post("/api/v1/webhooks/payme", json={"id": 1, "method": "CheckTransaction"})
    assert unauth.json()["error"]["code"] == -32504
    creds = base64.b64encode(b"Paycom:payme-test-key").decode("ascii")
    payme_ok = client.post(
        "/api/v1/webhooks/payme",
        headers={"Authorization": f"Basic {creds}"},
        json={
            "id": 2,
            "method": "CheckPerformTransaction",
            "params": {"account": {"account_id": acc_id}},
        },
    ).json()
    assert payme_ok["result"]["allow"] is True

    # Stripe timestamped signature + replay window
    now = int(time.time())
    stripe_body = json.dumps(
        {
            "id": "evt_stripe_1",
            "type": "checkout.session.completed",
            "data": {"object": {"amount_total": 1900, "metadata": {"account_id": acc_id}}},
        }
    ).encode("utf-8")
    v1 = hmac.new(
        b"whsec_test_secret", f"{now}.".encode() + stripe_body, hashlib.sha256
    ).hexdigest()
    s_ok = client.post(
        "/api/v1/webhooks/stripe",
        content=stripe_body,
        headers={"Stripe-Signature": f"t={now},v1={v1}", "Content-Type": "application/json"},
    )
    assert s_ok.status_code == 200
    old_ts = now - 600
    old_v1 = hmac.new(
        b"whsec_test_secret", f"{old_ts}.".encode() + stripe_body, hashlib.sha256
    ).hexdigest()
    s_old = client.post(
        "/api/v1/webhooks/stripe",
        content=stripe_body,
        headers={"Stripe-Signature": f"t={old_ts},v1={old_v1}", "Content-Type": "application/json"},
    )
    assert s_old.status_code == 401

