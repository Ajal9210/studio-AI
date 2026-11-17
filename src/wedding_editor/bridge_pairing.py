"""DPAPI-protected persistent local credential for the Premiere Bridge.

This is a device-pairing credential, not a subscription/license entitlement token.
A verified licensing flow may rotate it when the license or billing period changes.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import secrets
import tempfile
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_SCHEMA = "studio-ai-bridge-credential/1"
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_LICENSE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_PERIOD_PATTERN = re.compile(r"^[1-9][0-9]*:[1-9][0-9]*$")


class BridgeCredentialError(RuntimeError):
    """Credential cannot be safely loaded or stored."""


class VerifiedLicenseClaims(Protocol):
    """Shape returned by LicenseVerifier.verify; caller must verify signature first."""

    license_id: str
    issued_at: int
    expires_at: int


@dataclass(frozen=True)
class BridgeCredential:
    token: str
    license_id: str | None = None
    billing_period_id: str | None = None
    license_expires_at: int | None = None


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_protect(data: bytes) -> bytes:
    if os.name != "nt":
        raise BridgeCredentialError("Persistent Bridge credentials require Windows DPAPI.")
    source_buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = _DataBlob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(source), "Studio AI Premiere Bridge", None, None, None, 0x1,
        ctypes.byref(target),
    )
    if not ok:
        raise BridgeCredentialError("Windows DPAPI could not protect the Bridge credential.")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(target.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    if os.name != "nt":
        raise BridgeCredentialError("Persistent Bridge credentials require Windows DPAPI.")
    source_buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = _DataBlob()
    description = ctypes.c_wchar_p()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source), ctypes.byref(description), None, None, None, 0x1,
        ctypes.byref(target),
    )
    if not ok:
        raise BridgeCredentialError(
            "Windows DPAPI could not unlock the Bridge credential for this Windows user."
        )
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(target.pbData)


class BridgeCredentialStore:
    """Stores one device pairing token, encrypted for the current Windows user."""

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
                raise BridgeCredentialError("LOCALAPPDATA is unavailable.")
            path = Path(local_app_data) / "StudioAI" / "Security" / "premiere-bridge.bin"
        self.path = path
        self._protect = protect
        self._unprotect = unprotect

    def _read(self) -> BridgeCredential:
        try:
            payload = json.loads(self._unprotect(self.path.read_bytes()).decode("utf-8"))
        except BridgeCredentialError:
            raise
        except Exception as exc:
            raise BridgeCredentialError(
                "Saved Bridge credential is unreadable. It was not replaced."
            ) from exc
        if not isinstance(payload, dict) or payload.get("schema") != _SCHEMA:
            raise BridgeCredentialError("Saved Bridge credential has an unsupported schema.")
        token = payload.get("token")
        license_id = payload.get("license_id")
        period_id = payload.get("billing_period_id")
        expires_at = payload.get("license_expires_at")
        if not isinstance(token, str) or not _TOKEN_PATTERN.fullmatch(token):
            raise BridgeCredentialError("Saved Bridge credential is invalid.")
        if license_id is not None and (
            not isinstance(license_id, str)
            or not _LICENSE_ID_PATTERN.fullmatch(license_id)
        ):
            raise BridgeCredentialError("Saved license identity is invalid.")
        if period_id is not None and (
            not isinstance(period_id, str) or not _PERIOD_PATTERN.fullmatch(period_id)
        ):
            raise BridgeCredentialError("Saved billing period identity is invalid.")
        if expires_at is not None and (
            isinstance(expires_at, bool)
            or not isinstance(expires_at, int)
            or expires_at <= 0
        ):
            raise BridgeCredentialError("Saved license expiry is invalid.")
        license_fields = (license_id, period_id, expires_at)
        if any(value is None for value in license_fields) and not all(
            value is None for value in license_fields
        ):
            raise BridgeCredentialError("Saved license state is incomplete.")
        if period_id is not None:
            issued_at, period_expiry = (int(value) for value in period_id.split(":"))
            if period_expiry != expires_at or issued_at >= period_expiry:
                raise BridgeCredentialError("Saved billing period does not match license expiry.")
        return BridgeCredential(token, license_id, period_id, expires_at)

    def _write(self, credential: BridgeCredential) -> None:
        payload = json.dumps({
            "schema": _SCHEMA,
            "token": credential.token,
            "license_id": credential.license_id,
            "billing_period_id": credential.billing_period_id,
            "license_expires_at": credential.license_expires_at,
        }, sort_keys=True).encode("utf-8")
        encrypted = self._protect(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=self.path.parent, prefix=".bridge-", suffix=".tmp", delete=False
            ) as handle:
                temp_name = handle.name
                handle.write(encrypted)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        except OSError as exc:
            if temp_name:
                with suppress(OSError):
                    os.unlink(temp_name)
            raise BridgeCredentialError("Could not save the protected Bridge credential.") from exc

    def load_or_create(self) -> BridgeCredential:
        if self.path.exists():
            return self._read()
        credential = BridgeCredential(secrets.token_urlsafe(32))
        self._write(credential)
        return credential

    def activate_verified_license(self, claims: VerifiedLicenseClaims) -> BridgeCredential:
        """Rotate on a new, already-verified signed license billing period.

        The caller must obtain claims from LicenseVerifier.verify/evaluate first.
        Never pass unverified JSON or user-entered license identifiers here.
        """
        license_id = getattr(claims, "license_id", None)
        issued_at = getattr(claims, "issued_at", None)
        expires_at = getattr(claims, "expires_at", None)
        if (
            not isinstance(license_id, str)
            or not _LICENSE_ID_PATTERN.fullmatch(license_id)
            or isinstance(issued_at, bool)
            or not isinstance(issued_at, int)
            or isinstance(expires_at, bool)
            or not isinstance(expires_at, int)
            or issued_at <= 0
            or expires_at <= issued_at
        ):
            raise BridgeCredentialError("A valid verified license claims object is required.")
        period_id = f"{issued_at}:{expires_at}"
        if self.path.exists():
            current = self._read()
            if (current.license_id, current.billing_period_id) == (
                license_id, period_id
            ):
                return current
        credential = BridgeCredential(
            secrets.token_urlsafe(32),
            license_id,
            period_id,
            expires_at,
        )
        self._write(credential)
        return credential
