"""Ed25519 verification for server-issued AI Editor entitlements."""

from __future__ import annotations

import base64
import binascii
import json
import re
import time
from collections.abc import Mapping
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import ValidationError

from .models import OFFLINE_PAID_GRACE_SECONDS, LicenseClaims, LicenseDecision

_KEY_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")
_BASE64URL_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class LicenseVerificationError(ValueError):
    """Raised when a signed entitlement cannot be trusted."""


def _decode_base64url(value: str, *, expected_length: int | None = None) -> bytes:
    if not value or not _BASE64URL_PATTERN.fullmatch(value):
        raise LicenseVerificationError("Malformed base64url value.")
    try:
        decoded = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, binascii.Error) as exc:
        raise LicenseVerificationError("Malformed base64url value.") from exc
    if expected_length is not None and len(decoded) != expected_length:
        raise LicenseVerificationError("Unexpected cryptographic value length.")
    return decoded


class LicenseVerifier:
    """Verify signed tokens using public keys only; private keys never ship here."""

    def __init__(self, public_keys: Mapping[str, bytes]) -> None:
        if not public_keys:
            raise ValueError("At least one trusted license public key is required.")
        keys: dict[str, Ed25519PublicKey] = {}
        for key_id, raw_key in public_keys.items():
            if not _KEY_ID_PATTERN.fullmatch(key_id):
                raise ValueError(f"Invalid public key id: {key_id!r}")
            if not isinstance(raw_key, bytes) or len(raw_key) != 32:
                raise ValueError(f"Ed25519 public key '{key_id}' must be exactly 32 bytes.")
            keys[key_id] = Ed25519PublicKey.from_public_bytes(raw_key)
        self._public_keys = keys

    def verify(self, token: str) -> LicenseClaims:
        """Validate envelope, signature and claims. Does not consult the local clock."""
        if not isinstance(token, str) or not token or len(token) > 32768:
            raise LicenseVerificationError("License token is missing or too large.")
        try:
            envelope = json.loads(token)
        except json.JSONDecodeError as exc:
            raise LicenseVerificationError("License token is not valid JSON.") from exc
        if not isinstance(envelope, dict) or set(envelope) != {
            "alg",
            "kid",
            "payload",
            "signature",
        }:
            raise LicenseVerificationError("License token envelope is invalid.")
        if envelope.get("alg") != "Ed25519":
            raise LicenseVerificationError("Unsupported license signature algorithm.")
        key_id = envelope.get("kid")
        payload_encoded = envelope.get("payload")
        signature_encoded = envelope.get("signature")
        if (
            not isinstance(key_id, str)
            or not _KEY_ID_PATTERN.fullmatch(key_id)
            or key_id not in self._public_keys
        ):
            raise LicenseVerificationError("Unknown license signing key.")
        if not isinstance(payload_encoded, str) or not isinstance(signature_encoded, str):
            raise LicenseVerificationError("License token payload or signature is malformed.")

        payload = _decode_base64url(payload_encoded)
        signature = _decode_base64url(signature_encoded, expected_length=64)
        try:
            self._public_keys[key_id].verify(signature, payload)
        except InvalidSignature as exc:
            raise LicenseVerificationError("License signature verification failed.") from exc

        try:
            claims_data: Any = json.loads(payload.decode("utf-8"))
            claims = LicenseClaims.model_validate(claims_data)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise LicenseVerificationError("Signed license claims are invalid.") from exc
        return claims

    def evaluate(
        self,
        token: str | None,
        *,
        device_id: str,
        now: int | None = None,
        online_verified: bool = False,
    ) -> LicenseDecision:
        """Return a fail-closed access decision.

        A cached paid entitlement permits offline work through its signed expiry
        plus a fixed three-day offline grace period. The three-day trial has no
        grace extension. Online verification never grants grace after expiry.
        Revocations and payment changes made offline are learned at next sync.
        """
        if not token:
            return LicenseDecision(state="not_activated", reason="activation_required")
        try:
            claims = self.verify(token)
        except LicenseVerificationError:
            return LicenseDecision(
                state="invalid",
                reason="invalid_or_untrusted_token",
            )

        if claims.device_id != device_id:
            return LicenseDecision(
                state="device_mismatch",
                reason="token_bound_to_another_device",
                plan=claims.plan,
                expires_at=claims.expires_at,
            )

        current_time = int(time.time()) if now is None else now
        if current_time < claims.issued_at - 300:
            return LicenseDecision(
                state="invalid",
                reason="system_clock_before_issue_time",
                plan=claims.plan,
                expires_at=claims.expires_at,
            )
        if current_time >= claims.expires_at:
            offline_paid_grace_active = (
                not online_verified
                and claims.plan in {"monthly", "yearly", "owner"}
                and current_time < claims.expires_at + OFFLINE_PAID_GRACE_SECONDS
            )
            if offline_paid_grace_active:
                return LicenseDecision(
                    state="active",
                    reason="offline_grace_period",
                    plan=claims.plan,
                    expires_at=claims.expires_at,
                    online_verified=False,
                    can_start_jobs=True,
                    can_export=True,
                    features=claims.features,
                    max_slots=claims.max_slots,
                    ai_credits_remaining=claims.ai_credits_remaining,
                    ai_credits_carryover=claims.ai_credits_carryover,
                )
            return LicenseDecision(
                state="expired",
                reason="subscription_expired",
                plan=claims.plan,
                expires_at=claims.expires_at,
                online_verified=online_verified,
                features=claims.features,
                max_slots=claims.max_slots,
                ai_credits_remaining=claims.ai_credits_remaining,
                ai_credits_carryover=claims.ai_credits_carryover,
            )

        return LicenseDecision(
            state="active",
            reason="active" if online_verified else "offline_entitlement_valid",
            plan=claims.plan,
            expires_at=claims.expires_at,
            online_verified=online_verified,
            can_start_jobs=True,
            can_export=True,
            features=claims.features,
            max_slots=claims.max_slots,
            ai_credits_remaining=claims.ai_credits_remaining,
            ai_credits_carryover=claims.ai_credits_carryover,
        )
