"""Ed25519 verification for signed update manifests."""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import ValidationError

from .models import UpdateManifest

_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_B64_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class UpdateVerificationError(ValueError):
    """Raised when an update manifest is not trusted."""


class UpdateManifestVerifier:
    """Verify release metadata with public keys only."""

    def __init__(self, public_keys: Mapping[str, bytes]) -> None:
        if not public_keys:
            raise ValueError("At least one update public key is required.")
        self._keys: dict[str, Ed25519PublicKey] = {}
        for key_id, raw_key in public_keys.items():
            if not _KEY_ID_PATTERN.fullmatch(key_id) or len(raw_key) != 32:
                raise ValueError(f"Invalid Ed25519 update key: {key_id!r}")
            self._keys[key_id] = Ed25519PublicKey.from_public_bytes(raw_key)

    @staticmethod
    def _decode(value: str, expected_length: int | None = None) -> bytes:
        if not value or not _B64_PATTERN.fullmatch(value):
            raise UpdateVerificationError("Malformed update signature envelope.")
        try:
            result = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        except (ValueError, binascii.Error) as exc:
            raise UpdateVerificationError("Malformed update signature envelope.") from exc
        if expected_length is not None and len(result) != expected_length:
            raise UpdateVerificationError("Unexpected update signature length.")
        return result

    def verify(self, signed_manifest: str) -> UpdateManifest:
        if not isinstance(signed_manifest, str) or len(signed_manifest) > 131072:
            raise UpdateVerificationError("Update manifest is missing or too large.")
        try:
            envelope = json.loads(signed_manifest)
        except json.JSONDecodeError as exc:
            raise UpdateVerificationError("Update manifest envelope is not JSON.") from exc
        if not isinstance(envelope, dict) or set(envelope) != {
            "alg",
            "kid",
            "payload",
            "signature",
        }:
            raise UpdateVerificationError("Update manifest envelope is invalid.")
        if envelope.get("alg") != "Ed25519":
            raise UpdateVerificationError("Unsupported update signature algorithm.")
        key_id = envelope.get("kid")
        payload_value = envelope.get("payload")
        signature_value = envelope.get("signature")
        if (
            not isinstance(key_id, str)
            or not _KEY_ID_PATTERN.fullmatch(key_id)
            or key_id not in self._keys
        ):
            raise UpdateVerificationError("Unknown update signing key.")
        if not isinstance(payload_value, str) or not isinstance(signature_value, str):
            raise UpdateVerificationError("Update payload or signature is malformed.")
        payload = self._decode(payload_value)
        signature = self._decode(signature_value, 64)
        try:
            self._keys[key_id].verify(signature, payload)
        except InvalidSignature as exc:
            raise UpdateVerificationError("Update manifest signature is invalid.") from exc
        try:
            data: Any = json.loads(payload.decode("utf-8"))
            return UpdateManifest.model_validate(data)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise UpdateVerificationError("Signed update manifest failed validation.") from exc
