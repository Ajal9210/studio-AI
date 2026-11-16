"""Runtime configuration and DPAPI storage for signed Studio AI licenses."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any, cast

from ..bridge_pairing import (
    BridgeCredential,
    BridgeCredentialError,
    BridgeCredentialStore,
    _dpapi_protect,
    _dpapi_unprotect,
)
from .bridge_activation import (
    BridgeLicenseActivation,
    BridgeLicenseActivationError,
    activate_bridge_from_signed_token,
)
from .models import LicenseDecision
from .trusted_keys import TRUSTED_LICENSE_PUBLIC_KEYS
from .verifier import LicenseVerificationError, LicenseVerifier


class LicenseRuntimeError(RuntimeError):
    """License runtime is not configured or cannot safely authorize an action."""


def parse_trusted_public_keys(raw: str) -> dict[str, bytes]:
    """Parse key-id to base64url-encoded 32-byte Ed25519 public-key JSON."""
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LicenseRuntimeError(
            "Trusted license public-key configuration is not valid JSON."
        ) from exc
    if not isinstance(values, dict) or not values:
        raise LicenseRuntimeError("At least one trusted license public key must be configured.")
    keys: dict[str, bytes] = {}
    for key_id, encoded in values.items():
        if (
            not isinstance(key_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", key_id)
            or not isinstance(encoded, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]+", encoded)
        ):
            raise LicenseRuntimeError(
                "Trusted license keys must map string IDs to base64url values."
            )
        try:
            decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        except (ValueError, binascii.Error) as exc:
            raise LicenseRuntimeError(f"Public key '{key_id}' is malformed.") from exc
        if len(decoded) != 32:
            raise LicenseRuntimeError(f"Public key '{key_id}' must decode to exactly 32 bytes.")
        keys[key_id] = decoded
    return keys


def get_installation_device_id() -> str:
    """Derive a stable, non-reversible ID from the Windows installation MachineGuid."""
    if os.name != "nt":
        raise LicenseRuntimeError("License device binding currently requires Windows.")
    try:
        import winreg

        registry = cast(Any, winreg)
        with registry.OpenKey(
            registry.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
        ) as key:
            machine_guid, _ = registry.QueryValueEx(key, "MachineGuid")
    except (OSError, ImportError) as exc:
        raise LicenseRuntimeError("Could not read this Windows installation identity.") from exc
    if not isinstance(machine_guid, str) or not machine_guid.strip():
        raise LicenseRuntimeError("Windows installation identity is empty.")
    digest = hashlib.sha256(
        ("studio-ai-device-identity-v1:" + machine_guid.strip().casefold()).encode("utf-8")
    ).hexdigest()
    return "win-" + digest


class LicenseTokenStore:
    """DPAPI-protected signed license token, separate from the Bridge pairing token."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        protect: Callable[[bytes], bytes] = _dpapi_protect,
        unprotect: Callable[[bytes], bytes] = _dpapi_unprotect,
    ) -> None:
        if path is None:
            local_app_data = os.environ.get("LOCALAPPDATA")
            if not local_app_data:
                raise LicenseRuntimeError("LOCALAPPDATA is unavailable.")
            path = Path(local_app_data) / "StudioAI" / "Security" / "license-token.bin"
        self.path = path
        self._protect = protect
        self._unprotect = unprotect

    def save(self, token: str) -> None:
        if not isinstance(token, str) or not token or len(token) > 32768:
            raise LicenseRuntimeError("License token is missing or too large.")
        try:
            encrypted = self._protect(token.encode("utf-8"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary: str | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=self.path.parent, prefix=".license-", suffix=".tmp",
                    delete=False,
                ) as handle:
                    temporary = handle.name
                    handle.write(encrypted)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
            except OSError:
                if temporary:
                    with suppress(OSError):
                        os.unlink(temporary)
                raise
        except Exception as exc:
            raise LicenseRuntimeError("Could not securely save the signed license token.") from exc

    def load(self) -> str:
        try:
            token = self._unprotect(self.path.read_bytes()).decode("utf-8")
        except Exception as exc:
            raise LicenseRuntimeError(
                "Saved license token is unavailable or cannot be unlocked for this Windows user."
            ) from exc
        if not token or len(token) > 32768:
            raise LicenseRuntimeError("Saved license token is invalid.")
        return token


class LicenseRuntime:
    """Enforces signed entitlement before a Premiere Bridge credential is returned."""

    def __init__(
        self,
        *,
        verifier: LicenseVerifier,
        device_id: str,
        token_store: LicenseTokenStore,
        bridge_store: BridgeCredentialStore,
    ) -> None:
        self.verifier = verifier
        self.device_id = device_id
        self.token_store = token_store
        self.bridge_store = bridge_store

    def activate(self, token: str, *, now: int | None = None) -> BridgeLicenseActivation:
        try:
            claims = self.verifier.verify(token)
            decision = self.verifier.evaluate(
                token, device_id=self.device_id, now=now, online_verified=False
            )
            current_time = int(time.time()) if now is None else now
            if (
                decision.state != "active"
                or not decision.can_start_jobs
                or current_time < claims.issued_at
                or current_time >= claims.expires_at
            ):
                raise LicenseRuntimeError(
                    "Only a current, device-matched billing-period license can be activated."
                )
            # Persist the verified license first. If Bridge storage fails, the
            # next startup can safely retry the same activation without rotating back.
            self.token_store.save(token)
            return activate_bridge_from_signed_token(
                token,
                verifier=self.verifier,
                device_id=self.device_id,
                credential_store=self.bridge_store,
                now=now,
            )
        except (
            BridgeLicenseActivationError,
            BridgeCredentialError,
            LicenseVerificationError,
            LicenseRuntimeError,
            ValueError,
        ) as exc:
            raise LicenseRuntimeError(str(exc)) from exc

    def status(self, *, now: int | None = None) -> LicenseDecision:
        token = self.token_store.load()
        return self.verifier.evaluate(
            token, device_id=self.device_id, now=now, online_verified=False
        )

    def require_active_bridge_credential(self, *, now: int | None = None) -> BridgeCredential:
        token = self.token_store.load()
        try:
            activation = activate_bridge_from_signed_token(
                token,
                verifier=self.verifier,
                device_id=self.device_id,
                credential_store=self.bridge_store,
                now=now,
            )
        except (BridgeLicenseActivationError, BridgeCredentialError) as exc:
            raise LicenseRuntimeError(str(exc)) from exc
        return activation.credential


def create_license_runtime() -> LicenseRuntime:
    """Build production runtime from trusted deployment environment configuration."""
    keys = dict(TRUSTED_LICENSE_PUBLIC_KEYS)
    # Environment-supplied keys are development-only and require an explicit opt-in.
    if os.environ.get("STUDIO_AI_ALLOW_DEV_LICENSE_KEYS") == "1":
        raw_keys = os.environ.get("STUDIO_AI_LICENSE_PUBLIC_KEYS", "")
        if raw_keys:
            parsed_keys = parse_trusted_public_keys(raw_keys)
            keys.update({
                key_id: base64.urlsafe_b64encode(public_key).decode("ascii").rstrip("=")
                for key_id, public_key in parsed_keys.items()
            })
    if not keys:
        raise LicenseRuntimeError(
            "Publisher trusted public keys are not provisioned in this build. "
            "Development keys require STUDIO_AI_ALLOW_DEV_LICENSE_KEYS=1."
        )
    try:
        verifier = LicenseVerifier(parse_trusted_public_keys(json.dumps(keys)))
        return LicenseRuntime(
            verifier=verifier,
            device_id=get_installation_device_id(),
            token_store=LicenseTokenStore(),
            bridge_store=BridgeCredentialStore(),
        )
    except (ValueError, BridgeCredentialError, LicenseVerificationError) as exc:
        raise LicenseRuntimeError("License runtime configuration is invalid.") from exc
