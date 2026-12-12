"""Cryptographic webhook verifiers and billing metadata for Click, Payme, and Stripe.

Kept strictly on Python standard library primitives so verification runs identically
in both production containers and lightweight offline test suites.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

STRIPE_TOLERANCE_SECONDS = 300


def verify_click_signature(
    *,
    click_trans_id: str,
    service_id: str,
    secret_key: str,
    merchant_trans_id: str,
    amount: str,
    action: str,
    sign_time: str,
    supplied_sign: str,
    merchant_prepare_id: str = "",
) -> bool:
    """Verify Click Shop API MD5 signature (Prepare action=0, Complete action=1)."""
    if not secret_key or not supplied_sign:
        return False
    parts = [
        str(click_trans_id),
        str(service_id),
        secret_key,
        str(merchant_trans_id),
    ]
    if str(action) == "1":
        parts.append(str(merchant_prepare_id))
    parts.extend([str(amount), str(action), str(sign_time)])
    digest = hashlib.md5("".join(parts).encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest.casefold(), supplied_sign.strip().casefold())


def verify_payme_basic_auth(authorization_header: str | None, merchant_key: str) -> bool:
    """Verify Payme Merchant API JSON-RPC Basic auth header (Paycom:<merchant_key>)."""
    if not merchant_key or not authorization_header:
        return False
    if not authorization_header.startswith("Basic "):
        return False
    encoded = authorization_header.removeprefix("Basic ").strip()
    try:
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    expected = f"Paycom:{merchant_key}"
    return hmac.compare_digest(decoded, expected)


def verify_stripe_signature(
    payload: bytes,
    header_value: str | None,
    webhook_secret: str,
    *,
    now: int | None = None,
    tolerance_seconds: int = STRIPE_TOLERANCE_SECONDS,
) -> bool:
    """Verify Stripe-Signature header (`t=<unix>,v1=<hex>`) with replay-window check."""
    if not webhook_secret or not header_value:
        return False
    timestamp_str = ""
    signatures: list[str] = []
    for segment in header_value.split(","):
        key, sep, value = segment.strip().partition("=")
        if not sep:
            continue
        if key == "t":
            timestamp_str = value.strip()
        elif key == "v1" and value.strip():
            signatures.append(value.strip())
    if not timestamp_str or not signatures:
        return False
    try:
        timestamp = int(timestamp_str)
    except ValueError:
        return False
    current_ts = int(time.time()) if now is None else now
    if abs(current_ts - timestamp) > tolerance_seconds:
        return False
    signed_payload = f"{timestamp}.".encode("ascii") + payload
    expected = hmac.new(
        webhook_secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


def build_providers_summary(
    *,
    click_service_id: str,
    click_merchant_id: str,
    click_secret_key: str,
    payme_merchant_id: str,
    payme_merchant_key: str,
    stripe_webhook_secret: str,
    yearly_price_usd: int,
    addon_pack_price_usd: int,
) -> dict[str, Any]:
    """Return public billing provider availability without exposing secret keys."""
    return {
        "currency_base": "USD",
        "yearly_price_usd": yearly_price_usd,
        "addon_pack_price_usd": addon_pack_price_usd,
        "trial_days": 3,
        "base_slots": 3,
        "max_slots": 12,
        "credits_carryover": True,
        "providers": [
            {
                "id": "click",
                "name": "Click (Uzcard / Humo)",
                "region": "UZ",
                "configured": bool(click_service_id and click_merchant_id and click_secret_key),
                "webhook_mode": "prepare_complete_signed",
            },
            {
                "id": "payme",
                "name": "Payme (Uzcard / Humo)",
                "region": "UZ",
                "configured": bool(payme_merchant_id and payme_merchant_key),
                "webhook_mode": "jsonrpc_basic_auth",
            },
            {
                "id": "stripe",
                "name": "Stripe (Visa / Mastercard)",
                "region": "GLOBAL",
                "configured": bool(stripe_webhook_secret),
                "webhook_mode": "hmac_sha256_timestamped",
            },
        ],
    }


__all__ = [
    "STRIPE_TOLERANCE_SECONDS",
    "build_providers_summary",
    "verify_click_signature",
    "verify_payme_basic_auth",
    "verify_stripe_signature",
]
