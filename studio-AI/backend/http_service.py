"""HTTP API service layer for Ed25519 licensing, trials, subscriptions and updates."""

from __future__ import annotations

import hmac
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.licensing.authority import LicenseAuthority
from backend.licensing.subscription_registry import (
    SubscriptionRegistry,
    SubscriptionRegistryError,
)
from backend.licensing.trial_registry import TrialAlreadyUsedError, TrialRegistry
from backend.updates.authority import sign_update_manifest
from wedding_editor.updater.models import UpdateManifest

SubscriberVerifier = Callable[[str], str | None]


class BackendHTTPServer:
    """Thread-safe HTTP server exposing licensing, subscription and update routes."""

    MAX_REQUEST_BYTES = 64 * 1024

    def __init__(
        self,
        *,
        authority: LicenseAuthority,
        trial_registry: TrialRegistry,
        subscription_registry: SubscriptionRegistry,
        admin_token: str,
        verify_subscriber: SubscriberVerifier,
        update_manifest: UpdateManifest | None = None,
        update_signing_key: Ed25519PrivateKey | None = None,
        update_key_id: str = "upd-main",
    ) -> None:
        if len(admin_token) < 16:
            raise ValueError("admin_token must be at least 16 characters.")
        self.authority = authority
        self.trial_registry = trial_registry
        self.subscription_registry = subscription_registry
        self._admin_token = admin_token
        self._verify_subscriber = verify_subscriber
        self._update_manifest = update_manifest
        self._update_signing_key = update_signing_key
        self._update_key_id = update_key_id
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def _is_admin(self, auth_header: str) -> bool:
        prefix = "Bearer "
        if not auth_header.startswith(prefix):
            return False
        supplied = auth_header[len(prefix) :].strip()
        return hmac.compare_digest(supplied, self._admin_token)

    def _authenticate_subscriber(self, auth_header: str) -> str | None:
        prefix = "Bearer "
        if not auth_header.startswith(prefix):
            return None
        token = auth_header[len(prefix) :].strip()
        if not token:
            return None
        return self._verify_subscriber(token)

    def _new_handler(self) -> type[BaseHTTPRequestHandler]:
        service = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "StudioAIBackend/1"

            def log_message(self, format: str, *args: object) -> None:
                return None

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("application/json required")
                raw_len = self.headers.get("Content-Length", "0")
                length = int(raw_len)
                if length < 1 or length > service.MAX_REQUEST_BYTES:
                    raise ValueError("Invalid request body length.")
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("JSON object required.")
                return data

            def do_GET(self) -> None:
                route = urlparse(self.path).path
                if route == "/health":
                    self._send_json(
                        200,
                        {"ok": True, "service": "studio-ai-licensing-and-updates"},
                    )
                    return
                if route == "/updates/manifest":
                    if (
                        service._update_manifest is None
                        or service._update_signing_key is None
                    ):
                        self._send_json(404, {"error": "update_manifest_not_configured"})
                        return
                    signed = sign_update_manifest(
                        service._update_manifest,
                        service._update_signing_key,
                        key_id=service._update_key_id,
                    )
                    self._send_json(200, json.loads(signed))
                    return
                if route == "/admin/subscriptions":
                    if not service._is_admin(self.headers.get("Authorization", "")):
                        self._send_json(401, {"error": "admin_unauthorized"})
                        return
                    items = list(service.subscription_registry.list_subscriptions())
                    self._send_json(200, {"subscriptions": items})
                    return
                self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                route = urlparse(self.path).path
                auth = self.headers.get("Authorization", "")
                try:
                    payload = self._read_json()
                except (ValueError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return

                if route == "/trial/claim":
                    account_id = service._authenticate_subscriber(auth)
                    if not account_id:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    device_id = str(payload.get("device_id", "")).strip()
                    try:
                        token = service.trial_registry.issue_trial(
                            account_id=account_id,
                            device_id=device_id,
                            authority=service.authority,
                        )
                    except TrialAlreadyUsedError as exc:
                        self._send_json(409, {"error": str(exc)})
                        return
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(200, {"token": token, "plan": "trial"})
                    return

                if route == "/license/activate":
                    account_id = service._authenticate_subscriber(auth)
                    if not account_id:
                        self._send_json(401, {"error": "unauthorized"})
                        return
                    activation_key = str(payload.get("activation_key", "")).strip()
                    device_id = str(payload.get("device_id", "")).strip()
                    try:
                        token = service.subscription_registry.activate(
                            activation_key=activation_key,
                            account_id=account_id,
                            device_id=device_id,
                            authority=service.authority,
                        )
                    except SubscriptionRegistryError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(200, {"token": token, "status": "active"})
                    return

                if route == "/admin/subscriptions":
                    if not service._is_admin(auth):
                        self._send_json(401, {"error": "admin_unauthorized"})
                        return
                    try:
                        issued = service.subscription_registry.create_paid_subscription(
                            account_id=str(payload["account_id"]),
                            plan=payload["plan"],
                            expires_at=int(payload["expires_at"]),
                            payment_reference=str(payload["payment_reference"]),
                            max_devices=int(payload.get("max_devices", 2)),
                        )
                    except (KeyError, TypeError, ValueError, SubscriptionRegistryError) as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(
                        201,
                        {
                            "subscription_id": issued.subscription_id,
                            "account_id": issued.account_id,
                            "plan": issued.plan,
                            "expires_at": issued.expires_at,
                            "max_devices": issued.max_devices,
                            "activation_key": issued.activation_key,
                        },
                    )
                    return

                if route == "/admin/subscriptions/revoke":
                    if not service._is_admin(auth):
                        self._send_json(401, {"error": "admin_unauthorized"})
                        return
                    sub_id = str(payload.get("subscription_id", "")).strip()
                    revoked = service.subscription_registry.revoke_subscription(sub_id)
                    if not revoked:
                        self._send_json(404, {"error": "subscription_not_found"})
                        return
                    self._send_json(200, {"ok": True, "subscription_id": sub_id})
                    return

                self._send_json(404, {"error": "not_found"})

        return Handler

    def start(self, host: str = "127.0.0.1", port: int = 0) -> tuple[str, int]:
        if self._server is not None:
            raise RuntimeError("Backend HTTP server is already running.")
        self._server = ThreadingHTTPServer((host, port), self._new_handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="studio-ai-backend-http",
            daemon=True,
        )
        self._thread.start()
        addr, actual_port = self._server.server_address[:2]
        return str(addr), int(actual_port)

    def stop(self) -> None:
        if self._server is not None:
            srv = self._server
            th = self._thread
            self._server = None
            self._thread = None
            srv.shutdown()
            srv.server_close()
            if th is not None and th.is_alive():
                th.join(timeout=2.0)


__all__ = ["BackendHTTPServer", "SubscriberVerifier"]
