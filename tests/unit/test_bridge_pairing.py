"""Synthetic tests for protected Bridge credential persistence and billing rotation."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from wedding_editor.bridge_pairing import BridgeCredentialError, BridgeCredentialStore


def claims(issued_at: int, expires_at: int) -> SimpleNamespace:
    return SimpleNamespace(
        license_id="license-0001", issued_at=issued_at, expires_at=expires_at
    )


def protect(data: bytes) -> bytes:
    return b"TEST-ENCRYPTED:" + data[::-1]


def unprotect(data: bytes) -> bytes:
    prefix = b"TEST-ENCRYPTED:"
    if not data.startswith(prefix):
        raise ValueError("not encrypted")
    return data[len(prefix):][::-1]


class BridgeCredentialStoreTests(unittest.TestCase):
    def test_pairing_token_survives_bridge_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "credential.bin"
            first = BridgeCredentialStore(
                path, protect=protect, unprotect=unprotect
            ).load_or_create()
            second = BridgeCredentialStore(
                path, protect=protect, unprotect=unprotect
            ).load_or_create()
            self.assertEqual(first, second)
            self.assertGreaterEqual(len(first.token), 32)
            self.assertNotIn(first.token.encode(), path.read_bytes())

    def test_same_billing_period_keeps_same_token(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BridgeCredentialStore(Path(folder) / "credential.bin",
                                          protect=protect, unprotect=unprotect)
            first = store.activate_verified_license(claims(1_800_000_000, 1_802_678_400))
            again = store.activate_verified_license(claims(1_800_000_000, 1_802_678_400))
            self.assertEqual(first, again)

    def test_new_billing_period_rotates_token(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BridgeCredentialStore(Path(folder) / "credential.bin",
                                          protect=protect, unprotect=unprotect)
            first = store.activate_verified_license(claims(1_800_000_000, 1_802_678_400))
            renewed = store.activate_verified_license(claims(1_802_678_400, 1_805_356_800))
            self.assertNotEqual(first.token, renewed.token)
            self.assertEqual(renewed.license_id, "license-0001")
            self.assertEqual(renewed.billing_period_id, "1802678400:1805356800")
            self.assertEqual(renewed.license_expires_at, 1_805_356_800)

    def test_corrupt_credential_fails_closed_without_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "credential.bin"
            path.write_bytes(b"corrupt")
            with self.assertRaises(BridgeCredentialError):
                BridgeCredentialStore(path, protect=protect, unprotect=unprotect).load_or_create()
            self.assertEqual(path.read_bytes(), b"corrupt")



    def test_rejects_pairing_tokens_with_whitespace_or_invalid_characters(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "credential.bin"
            payload = {"schema": "studio-ai-bridge-credential/1", "token": "x" * 31 + " ",
                       "license_id": None, "billing_period_id": None,
                       "license_expires_at": None}
            path.write_bytes(protect(json.dumps(payload).encode("utf-8")))
            with self.assertRaises(BridgeCredentialError):
                BridgeCredentialStore(path, protect=protect, unprotect=unprotect).load_or_create()
            self.assertTrue(path.exists())

    def test_rejects_inconsistent_license_expiry(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "credential.bin"
            payload = {"schema": "studio-ai-bridge-credential/1", "token": "x" * 43,
                       "license_id": "license-0001",
                       "billing_period_id": "1800000000:1802678400",
                       "license_expires_at": 1802678401}
            path.write_bytes(protect(json.dumps(payload).encode("utf-8")))
            with self.assertRaises(BridgeCredentialError):
                BridgeCredentialStore(path, protect=protect, unprotect=unprotect).load_or_create()

    def test_rejects_boolean_license_timestamps(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BridgeCredentialStore(Path(folder) / "credential.bin",
                                          protect=protect, unprotect=unprotect)
            with self.assertRaises(BridgeCredentialError):
                store.activate_verified_license(claims(True, 1_802_678_400))

    def test_rejects_empty_license_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BridgeCredentialStore(Path(folder) / "credential.bin",
                                          protect=protect, unprotect=unprotect)
            with self.assertRaises(BridgeCredentialError):
                store.activate_verified_license(
                    SimpleNamespace(license_id="", issued_at=1_800_000_000,
                                    expires_at=1_802_678_400)
                )

if __name__ == "__main__":
    unittest.main()
