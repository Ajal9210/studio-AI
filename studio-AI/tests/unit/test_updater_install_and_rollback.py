"""Unit tests for UpdateManager atomic install and SHA-256 rollback."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.updater.manager import UpdateError, UpdateManager
from wedding_editor.updater.verifier import UpdateManifestVerifier


def _make_manager(tmp_path: Path) -> UpdateManager:
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    verifier = UpdateManifestVerifier({"upd-1": pub})
    return UpdateManager(
        verifier,
        staging_root=tmp_path / "stage",
        protected_roots=(tmp_path / "source", tmp_path / "output"),
    )


def test_install_staged_component_and_rollback(tmp_path: Path) -> None:
    mgr = _make_manager(tmp_path)
    target = tmp_path / "app" / "plugin.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"v1-original-binary")

    v2_bytes = b"v2-upgraded-binary"
    v2_sha = hashlib.sha256(v2_bytes).hexdigest()
    staged = mgr.staging_root / "plugin-2.0.0.package"
    staged.write_bytes(v2_bytes)

    mgr.install_staged_component(staged, target_file=target, expected_sha256=v2_sha)
    assert target.read_bytes() == v2_bytes

    mgr.rollback_last_install()
    assert target.read_bytes() == b"v1-original-binary"


def test_install_rejects_protected_source_or_hash_mismatch(tmp_path: Path) -> None:
    mgr = _make_manager(tmp_path)
    staged = mgr.staging_root / "bad.package"
    staged.write_bytes(b"payload")
    real_sha = hashlib.sha256(b"payload").hexdigest()

    with pytest.raises(UpdateError, match="SHA-256 mismatch"):
        mgr.install_staged_component(
            staged,
            target_file=tmp_path / "app" / "x.bin",
            expected_sha256="0" * 64,
        )

    with pytest.raises(UpdateError, match="protected"):
        mgr.install_staged_component(
            staged,
            target_file=tmp_path / "source" / "protected.bin",
            expected_sha256=real_sha,
        )
