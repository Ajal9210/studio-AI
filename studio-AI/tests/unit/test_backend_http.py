"""Tests for BackendHTTPServer (trials, paid subscriptions, revocation & updates)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.http_service import BackendHTTPServer
from backend.licensing.authority import LicenseAuthority
from backend.licensing.subscription_registry import SubscriptionRegistry
from backend.licensing.trial_registry import TrialRegistry
from wedding_editor.updater.models import UpdateManifest


def _call(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    body: dict[str, object] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, object]]:
    headers: dict[str, str] = {}
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        f"http://{host}:{port}{path}",
        method=method,
        headers=headers,
        data=data,
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_backend_http_lifecycle_trial_subscription_and_updates(tmp_path: Path) -> None:
    lic_key = Ed25519PrivateKey.generate()
    upd_key = Ed25519PrivateKey.generate()
    authority = LicenseAuthority(lic_key, key_id="lic-test")
    trials = TrialRegistry(tmp_path / "trials.db")
    subs = SubscriptionRegistry(tmp_path / "subs.db")
    manifest = UpdateManifest(
        app_version="2.0.0",
        channel="stable",
        published_at=int(time.time()),
        components=(),
    )

    tokens = {"sub-token-123": "user-karimov"}
    server = BackendHTTPServer(
        authority=authority,
        trial_registry=trials,
        subscription_registry=subs,
        admin_token="admin-secret-token-123456",
        verify_subscriber=lambda t: tokens.get(t),
        update_manifest=manifest,
        update_signing_key=upd_key,
        update_key_id="upd-test",
    )
    host, port = server.start()
    try:
        status, health = _call(host, port, "GET", "/health")
        assert status == 200
        assert health["ok"] is True

        status, upd = _call(host, port, "GET", "/updates/manifest")
        assert status == 200
        assert upd["kid"] == "upd-test"

        status, trial = _call(
            host,
            port,
            "POST",
            "/trial/claim",
            body={"device_id": "device-win-0001"},
            token="sub-token-123",
        )
        assert status == 200
        assert trial["plan"] == "trial"

        # Second trial claim for same account is rejected
        status, second = _call(
            host,
            port,
            "POST",
            "/trial/claim",
            body={"device_id": "device-win-0001"},
            token="sub-token-123",
        )
        assert status == 409

        # Admin creates subscription and user activates device
        status, created = _call(
            host,
            port,
            "POST",
            "/admin/subscriptions",
            body={
                "account_id": "user-karimov",
                "plan": "yearly",
                "expires_at": int(time.time()) + 86400,
                "payment_reference": "pay-001",
                "max_devices": 2,
            },
            token="admin-secret-token-123456",
        )
        assert status == 201
        status, activated = _call(
            host,
            port,
            "POST",
            "/license/activate",
            body={
                "activation_key": created["activation_key"],
                "device_id": "device-win-0001",
            },
            token="sub-token-123",
        )
        assert status == 200
        assert activated["status"] == "active"
    finally:
        server.stop()
