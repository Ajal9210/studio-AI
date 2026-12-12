"""Helpers for loading public keys and invoking signed UpdateManager workflows."""

from __future__ import annotations

import base64
import binascii
import json
import re
from pathlib import Path

from wedding_editor.core.config import AppConfig

from .manager import MAX_MANIFEST_BYTES, UpdateError, UpdateManager
from .verifier import UpdateManifestVerifier, UpdateVerificationError

_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _decode_public_key_bytes(raw: object) -> bytes:
    if not isinstance(raw, str) or not raw.strip():
        raise UpdateVerificationError("Update public key must be a non-empty string.")
    value = raw.strip()
    if len(value) == 64:
        try:
            decoded = bytes.fromhex(value)
        except ValueError as exc:
            raise UpdateVerificationError("Invalid hex Ed25519 update public key.") from exc
        if len(decoded) == 32:
            return decoded
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = value + "=" * (-len(value) % 4)
            decoded = decoder(padded)
            if len(decoded) == 32:
                return decoded
        except (ValueError, binascii.Error):
            continue
    raise UpdateVerificationError("Update public key must decode to exactly 32 bytes.")


def load_update_public_keys(path: Path) -> dict[str, bytes]:
    """Load Ed25519 update public keys from JSON."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UpdateError(f"Update public keys file could not be read: {exc}") from exc
    if not isinstance(payload, dict) or not payload:
        raise UpdateError("Update public keys JSON must be a non-empty object.")
    keys: dict[str, bytes] = {}
    for key_id, raw_key in payload.items():
        if not isinstance(key_id, str) or not _KEY_ID_PATTERN.fullmatch(key_id):
            raise UpdateError(f"Invalid update public key id: {key_id!r}")
        keys[key_id] = _decode_public_key_bytes(raw_key)
    return keys


def build_update_manager(
    public_keys_path: Path,
    *,
    config: AppConfig | None = None,
    staging_root: Path | None = None,
) -> UpdateManager:
    """Create an UpdateManager separated from all protected SOURCE/OUTPUT roots."""
    keys = load_update_public_keys(public_keys_path)
    verifier = UpdateManifestVerifier(keys)
    protected: list[Path] = []
    if config is not None:
        protected.extend(config.source_roots)
        if config.output_root is not None:
            protected.append(config.output_root)
    return UpdateManager(verifier, staging_root=staging_root, protected_roots=protected)


def read_signed_manifest(source: str, manager: UpdateManager) -> str:
    """Fetch HTTPS manifest or read a local signed manifest JSON file safely."""
    if source.startswith("https://"):
        return manager.fetch_manifest(source)
    if source.startswith("http://"):
        raise UpdateError("Update manifest URL must use HTTPS.")
    manifest_file = Path(source)
    if not manifest_file.is_file():
        raise UpdateError(f"Update manifest file not found: {source}")
    if manifest_file.stat().st_size > MAX_MANIFEST_BYTES:
        raise UpdateError("Update manifest exceeds the 128 KB safety limit.")
    try:
        return manifest_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UpdateError("Update manifest file could not be read as UTF-8.") from exc


__all__ = [
    "build_update_manager",
    "load_update_public_keys",
    "read_signed_manifest",
]
