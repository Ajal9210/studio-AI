"""Server-only Ed25519 license issuer. Never package this module with the desktop app."""

from __future__ import annotations

import base64
import json
import re
import uuid
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.licensing.models import LicenseClaims

_KEY_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")


class LicenseIssuanceError(ValueError):
    """Raised when server-side issuance rules are violated."""


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def load_ed25519_private_key(path: Path) -> Ed25519PrivateKey:
    """Load a PEM private key from a server-only secret path."""
    try:
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    except (OSError, ValueError, TypeError) as exc:
        raise LicenseIssuanceError("Could not load the server signing key.") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise LicenseIssuanceError("The server signing key must be Ed25519.")
    return key


class LicenseAuthority:
    """Create signed entitlements. The private key must remain on the server."""

    def __init__(self, private_key: Ed25519PrivateKey, *, key_id: str) -> None:
        if not _KEY_ID_PATTERN.fullmatch(key_id):
            raise ValueError("Invalid signing key id.")
        self._private_key = private_key
        self.key_id = key_id

    def public_key_bytes(self) -> bytes:
        return self._private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )

    def _sign(self, claims: LicenseClaims) -> str:
        payload = json.dumps(
            claims.model_dump(mode="json", by_alias=True),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        signature = self._private_key.sign(payload)
        envelope = {
            "alg": "Ed25519",
            "kid": self.key_id,
            "payload": _base64url(payload),
            "signature": _base64url(signature),
        }
        return json.dumps(
            envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    def issue_trial(
        self,
        *,
        account_id: str,
        device_id: str,
        now: int,
    ) -> str:
        """Issue exactly one three-day entitlement after account authentication."""
        from wedding_editor.licensing.models import CAPABILITY_CATALOGUE, TRIAL_DURATION_SECONDS

        claims = LicenseClaims(
            license_id=uuid.uuid4().hex,
            account_id=account_id,
            device_id=device_id,
            plan="trial",
            issued_at=now,
            expires_at=now + TRIAL_DURATION_SECONDS,
            features=CAPABILITY_CATALOGUE[:3],
            max_slots=3,
            ai_credits_remaining=10,
            ai_credits_carryover=False,
        )
        return self._sign(claims)

    def issue_paid_entitlement(
        self,
        *,
        account_id: str,
        device_id: str,
        plan: Literal["monthly", "yearly"],
        issued_at: int,
        expires_at: int,
        payment_reference: str,
        features: tuple[str, ...] = (),
        max_slots: int = 3,
        ai_credits_remaining: int = 0,
        ai_credits_carryover: bool = True,
    ) -> str:
        """Issue a paid entitlement only after a trusted payment adapter confirms it."""
        if not payment_reference.strip():
            raise LicenseIssuanceError("A verified payment reference is required.")
        if plan not in {"monthly", "yearly"}:
            raise LicenseIssuanceError("Only monthly and yearly paid plans are supported.")
        claims = LicenseClaims(
            license_id=uuid.uuid4().hex,
            account_id=account_id,
            device_id=device_id,
            plan=plan,
            issued_at=issued_at,
            expires_at=expires_at,
            features=features,
            max_slots=max_slots,
            ai_credits_remaining=ai_credits_remaining,
            ai_credits_carryover=ai_credits_carryover,
        )
        return self._sign(claims)
