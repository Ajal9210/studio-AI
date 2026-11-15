"""Synthetic signed-token tests for Bridge license activation and rotation."""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.bridge_pairing import BridgeCredentialStore
from wedding_editor.licensing.bridge_activation import (
    BridgeLicenseActivationError,
    activate_bridge_from_signed_token,
)
from wedding_editor.licensing.verifier import LicenseVerifier


def b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


class SignedBridgeActivationTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        public_key = self.private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        self.verifier = LicenseVerifier({"test-key-1": public_key})
        self.device_id = "device-test-0001"
        self.now = 1_800_000_100

    def signed_token(
        self,
        *,
        license_id: str = "license-test-0001",
        device_id: str | None = None,
        issued_at: int = 1_800_000_000,
        expires_at: int = 1_802_678_400,
    ) -> str:
        payload = json.dumps(
            {
                "schema": "karimov-license/1",
                "license_id": license_id,
                "account_id": "account-test",
                "device_id": device_id or self.device_id,
                "plan": "monthly",
                "issued_at": issued_at,
                "expires_at": expires_at,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        signature = self.private_key.sign(payload)
        return json.dumps(
            {
                "alg": "Ed25519",
                "kid": "test-key-1",
                "payload": b64url(payload),
                "signature": b64url(signature),
            },
            separators=(",", ":"),
        )

    @staticmethod
    def make_store(folder: str) -> BridgeCredentialStore:
        path = Path(folder) / "credential.bin"

        def protect(data: bytes) -> bytes:
            return b"TEST:" + data[::-1]

        def unprotect(data: bytes) -> bytes:
            if not data.startswith(b"TEST:"):
                raise ValueError("invalid synthetic envelope")
            return data[5:][::-1]

        return BridgeCredentialStore(path, protect=protect, unprotect=unprotect)

    def test_signed_active_license_activates_pairing(self):
        with tempfile.TemporaryDirectory() as folder:
            result = activate_bridge_from_signed_token(
                self.signed_token(),
                verifier=self.verifier,
                device_id=self.device_id,
                credential_store=self.make_store(folder),
                now=self.now,
            )
            self.assertEqual(result.license_id, "license-test-0001")
            self.assertEqual(result.plan, "monthly")
            self.assertEqual(result.expires_at, 1_802_678_400)
            self.assertGreaterEqual(len(result.credential.token), 32)

    def test_same_period_is_idempotent_and_new_period_rotates(self):
        with tempfile.TemporaryDirectory() as folder:
            store = self.make_store(folder)
            first = activate_bridge_from_signed_token(
                self.signed_token(), verifier=self.verifier,
                device_id=self.device_id, credential_store=store, now=self.now,
            )
            same = activate_bridge_from_signed_token(
                self.signed_token(), verifier=self.verifier,
                device_id=self.device_id, credential_store=store, now=self.now,
            )
            renewed = activate_bridge_from_signed_token(
                self.signed_token(
                    issued_at=1_802_678_400, expires_at=1_805_356_800
                ),
                verifier=self.verifier, device_id=self.device_id,
                credential_store=store, now=1_802_678_500,
            )
            self.assertEqual(first.credential.token, same.credential.token)
            self.assertNotEqual(first.credential.token, renewed.credential.token)

    def test_wrong_device_is_rejected_without_creating_credential(self):
        with tempfile.TemporaryDirectory() as folder:
            store = self.make_store(folder)
            with self.assertRaises(BridgeLicenseActivationError):
                activate_bridge_from_signed_token(
                    self.signed_token(device_id="another-device-0001"),
                    verifier=self.verifier, device_id=self.device_id,
                    credential_store=store, now=self.now,
                )
            self.assertFalse(store.path.exists())

    def test_expired_license_and_offline_grace_cannot_rotate_pairing(self):
        with tempfile.TemporaryDirectory() as folder:
            store = self.make_store(folder)
            with self.assertRaises(BridgeLicenseActivationError):
                activate_bridge_from_signed_token(
                    self.signed_token(
                        issued_at=1_790_000_000, expires_at=1_799_999_999
                    ),
                    verifier=self.verifier, device_id=self.device_id,
                    credential_store=store, now=self.now,
                )
            self.assertFalse(store.path.exists())

    def test_invalid_signature_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            store = self.make_store(folder)
            token = self.signed_token()
            envelope = json.loads(token)
            envelope["signature"] = b64url(b"\x00" * 64)
            with self.assertRaises(BridgeLicenseActivationError):
                activate_bridge_from_signed_token(
                    json.dumps(envelope), verifier=self.verifier,
                    device_id=self.device_id, credential_store=store, now=self.now,
                )
            self.assertFalse(store.path.exists())


if __name__ == "__main__":
    unittest.main()
