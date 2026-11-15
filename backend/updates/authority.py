"""Server-side signing helper for update manifests."""

from __future__ import annotations

import base64
import json
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.updater.models import UpdateManifest

_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def sign_update_manifest(
    manifest: UpdateManifest,
    private_key: Ed25519PrivateKey,
    *,
    key_id: str,
) -> str:
    if not _KEY_ID_PATTERN.fullmatch(key_id):
        raise ValueError("Invalid update signing key id.")
    payload = json.dumps(
        manifest.model_dump(mode="json", by_alias=True),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    signature = private_key.sign(payload)
    envelope = {
        "alg": "Ed25519",
        "kid": key_id,
        "payload": base64.urlsafe_b64encode(payload).decode("ascii").rstrip("="),
        "signature": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("="),
    }
    return json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
