"""Password hashing, OAuth2 Google token checks, RBAC, and Ed25519 signing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from typing import Any

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=16384,
            r=8,
            p=1,
        )
        return hmac.compare_digest(derived.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_hmac_signature(body: bytes, secret: str, supplied_sig: str) -> bool:
    if not secret or not supplied_sig:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied_sig.strip())


async def verify_google_id_token(id_token: str, expected_client_id: str) -> dict[str, Any]:
    if not expected_client_id.strip():
        raise ValueError("Google OAuth client ID is not configured on the server.")
    if not id_token.strip():
        raise ValueError("Google ID token is required.")
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": id_token.strip()},
        )
    if resp.status_code != 200:
        raise ValueError("Google token verification failed.")
    data = resp.json()
    if data.get("aud") != expected_client_id.strip():
        raise ValueError("Google token audience mismatch.")
    if str(data.get("email_verified", "")).lower() not in {"true", "1"}:
        raise ValueError("Google account email is not verified.")
    if not data.get("email") or not data.get("sub"):
        raise ValueError("Google token missing email or subject.")
    return dict(data)


def sign_entitlement(
    *,
    private_pem: str,
    key_id: str,
    account_id: str,
    device_id: str,
    plan: str,
    issued_at: int,
    expires_at: int,
    features: tuple[str, ...],
    max_slots: int,
    ai_credits_remaining: int,
    ai_credits_carryover: bool,
) -> str:
    normalized_pem = private_pem.replace("\\n", "\n").strip()
    if not normalized_pem:
        raise RuntimeError("STUDIO_AI_ED25519_PRIVATE_PEM must be configured on the server.")
    key = serialization.load_pem_private_key(normalized_pem.encode("utf-8"), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise RuntimeError("Configured signing key is not Ed25519.")
    claims = {
        "schema": "karimov-license/1",
        "license_id": uuid.uuid4().hex,
        "account_id": account_id,
        "device_id": device_id,
        "plan": plan,
        "issued_at": issued_at,
        "expires_at": expires_at,
        "features": list(features),
        "max_slots": max_slots,
        "ai_credits_remaining": ai_credits_remaining,
        "ai_credits_carryover": ai_credits_carryover,
    }
    payload = json.dumps(claims, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    signature = key.sign(payload)
    b64_payload = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    b64_sig = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return json.dumps(
        {"alg": "Ed25519", "kid": key_id, "payload": b64_payload, "signature": b64_sig},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
