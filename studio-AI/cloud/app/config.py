"""Environment-driven configuration for Studio AI Cloud API."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CloudSettings:
    database_url: str
    signing_secret: str
    google_client_id: str
    payment_webhook_secret: str
    click_service_id: str
    click_merchant_id: str
    click_secret_key: str
    payme_merchant_id: str
    payme_merchant_key: str
    stripe_webhook_secret: str
    ed25519_private_pem: str
    ed25519_key_id: str
    cors_origins: tuple[str, ...]
    owner_email: str = "karimov.video.edit@gmail.com"
    dev_return_tokens: bool = False
    trial_days: int = 3
    yearly_price_usd: int = 19
    addon_pack_price_usd: int = 9
    base_feature_slots: int = 3
    max_feature_slots: int = 12


def load_settings() -> CloudSettings:
    raw_origins = os.environ.get(
        "STUDIO_AI_CORS_ORIGINS", "http://localhost:3000,http://localhost:3001"
    )
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    dev_tokens = os.environ.get("STUDIO_AI_DEV_RETURN_TOKENS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    return CloudSettings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://studioai:studioai@localhost:5432/studio_ai",
        ),
        signing_secret=os.environ.get("STUDIO_AI_SESSION_SECRET", ""),
        google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""),
        payment_webhook_secret=os.environ.get("STUDIO_AI_WEBHOOK_SECRET", ""),
        click_service_id=os.environ.get("CLICK_SERVICE_ID", ""),
        click_merchant_id=os.environ.get("CLICK_MERCHANT_ID", ""),
        click_secret_key=os.environ.get("CLICK_SECRET_KEY", ""),
        payme_merchant_id=os.environ.get("PAYME_MERCHANT_ID", ""),
        payme_merchant_key=os.environ.get("PAYME_MERCHANT_KEY", ""),
        stripe_webhook_secret=os.environ.get("STRIPE_WEBHOOK_SECRET", ""),
        ed25519_private_pem=os.environ.get("STUDIO_AI_ED25519_PRIVATE_PEM", ""),
        ed25519_key_id=os.environ.get("STUDIO_AI_ED25519_KEY_ID", "cloud-main-1"),
        cors_origins=origins,
        owner_email=os.environ.get(
            "STUDIO_AI_OWNER_EMAIL", "karimov.video.edit@gmail.com"
        )
        .strip()
        .casefold(),
        dev_return_tokens=dev_tokens,
    )
