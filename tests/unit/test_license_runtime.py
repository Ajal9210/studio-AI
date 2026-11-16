"""Synthetic tests for protected license token persistence and runtime gating."""

from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from wedding_editor.licensing.runtime import (
    LicenseRuntime,
    LicenseRuntimeError,
    LicenseTokenStore,
    parse_trusted_public_keys,
)
from wedding_editor.licensing.verifier import LicenseVerificationError


def protect(value: bytes) -> bytes:
    return b"TEST:" + value[::-1]


def unprotect(value: bytes) -> bytes:
    if not value.startswith(b"TEST:"):
        raise ValueError("invalid test envelope")
    return value[5:][::-1]


class _Verifier:
    def evaluate(
        self, token: str, *, device_id: str, now: int | None = None,
        online_verified: bool = False,
    ):
        if token == "bad":
            return SimpleNamespace(state="invalid", can_start_jobs=False, reason="invalid")
        return SimpleNamespace(state="active", can_start_jobs=True, reason="active")

    def verify(self, token: str):
        if token == "bad":
            raise LicenseVerificationError("bad token")
        return SimpleNamespace(
            license_id="license-test-001",
            issued_at=100,
            expires_at=200,
            plan="monthly",
        )


class _BridgeStore:
    def __init__(self):
        self.calls = 0

    def activate_verified_license(self, claims):
        self.calls += 1
        return SimpleNamespace(token="pairing-token-" + str(self.calls))


class LicenseRuntimeTests(unittest.TestCase):
    def test_public_key_config_requires_exact_ed25519_size(self):
        encoded = base64.urlsafe_b64encode(b"k" * 32).decode().rstrip("=")
        self.assertEqual(parse_trusted_public_keys('{"test":"' + encoded + '"}')["test"], b"k" * 32)
        with self.assertRaises(LicenseRuntimeError):
            parse_trusted_public_keys('{"test":"short"}')

    def test_license_token_is_protected_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "license.bin"
            first = LicenseTokenStore(path, protect=protect, unprotect=unprotect)
            first.save("signed-token")
            second = LicenseTokenStore(path, protect=protect, unprotect=unprotect)
            self.assertEqual(second.load(), "signed-token")
            self.assertNotIn(b"signed-token", path.read_bytes())

    def test_corrupt_license_token_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "license.bin"
            path.write_bytes(b"corrupt")
            store = LicenseTokenStore(path, protect=protect, unprotect=unprotect)
            with self.assertRaises(LicenseRuntimeError):
                store.load()
            self.assertEqual(path.read_bytes(), b"corrupt")

    def test_bridge_credential_is_never_returned_without_saved_valid_license(self):
        with tempfile.TemporaryDirectory() as folder:
            token_store = LicenseTokenStore(
                Path(folder) / "license.bin", protect=protect, unprotect=unprotect
            )
            bridge_store = _BridgeStore()
            runtime = LicenseRuntime(
                verifier=_Verifier(), device_id="device-test-001",
                token_store=token_store, bridge_store=bridge_store,
            )
            with self.assertRaises(LicenseRuntimeError):
                runtime.require_active_bridge_credential()
            self.assertEqual(bridge_store.calls, 0)

    def test_activation_saves_license_and_runtime_rechecks_before_bridge(self):
        with tempfile.TemporaryDirectory() as folder:
            token_store = LicenseTokenStore(
                Path(folder) / "license.bin", protect=protect, unprotect=unprotect
            )
            bridge_store = _BridgeStore()
            runtime = LicenseRuntime(
                verifier=_Verifier(), device_id="device-test-001",
                token_store=token_store, bridge_store=bridge_store,
            )
            runtime.activate("signed-token", now=150)
            self.assertEqual(token_store.load(), "signed-token")
            credential = runtime.require_active_bridge_credential(now=150)
            self.assertTrue(credential.token.startswith("pairing-token-"))
            self.assertEqual(bridge_store.calls, 2)

    def test_activation_rejects_invalid_token_and_does_not_save(self):
        with tempfile.TemporaryDirectory() as folder:
            token_store = LicenseTokenStore(
                Path(folder) / "license.bin", protect=protect, unprotect=unprotect
            )
            runtime = LicenseRuntime(
                verifier=_Verifier(), device_id="device-test-001",
                token_store=token_store, bridge_store=_BridgeStore(),
            )
            with self.assertRaises(LicenseRuntimeError):
                runtime.activate("bad", now=150)
            self.assertFalse(token_store.path.exists())


    def test_expired_license_is_not_saved_or_paired(self):
        with tempfile.TemporaryDirectory() as folder:
            token_store = LicenseTokenStore(
                Path(folder) / "license.bin", protect=protect, unprotect=unprotect
            )
            bridge_store = _BridgeStore()
            runtime = LicenseRuntime(
                verifier=_Verifier(), device_id="device-test-001",
                token_store=token_store, bridge_store=bridge_store,
            )
            with self.assertRaises(LicenseRuntimeError):
                runtime.activate("signed-token", now=200)
            self.assertFalse(token_store.path.exists())
            self.assertEqual(bridge_store.calls, 0)



if __name__ == "__main__":
    unittest.main()
