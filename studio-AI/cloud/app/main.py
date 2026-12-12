"""Studio AI Cloud FastAPI application (Auth, Billing, Licensing, AI Router, Admin)."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import load_settings
from .db import (
    AccountRow,
    AuditEventRow,
    AuthTokenRow,
    DeviceRow,
    PaymentEventRow,
    ReleaseRow,
    SessionRow,
    SubscriptionRow,
    TrialClaimRow,
    build_session_factory,
)
from .payments import (
    build_providers_summary,
    verify_click_signature,
    verify_payme_basic_auth,
    verify_stripe_signature,
)
from .security import (
    hash_password,
    hash_token,
    sign_entitlement,
    verify_google_id_token,
    verify_hmac_signature,
    verify_password,
)

TRIAL_SECONDS = 3 * 24 * 60 * 60
CAPABILITY_CATALOG = [
    {"id": "profile.wedding", "label": "AI Wedding", "category": "profile"},
    {"id": "profile.commercial", "label": "AI Commercial", "category": "profile"},
    {"id": "profile.product", "label": "AI Product", "category": "profile"},
    {"id": "profile.social", "label": "AI Social Media", "category": "profile"},
    {"id": "profile.automotive", "label": "AI Automotive", "category": "profile"},
    {"id": "profile.motion", "label": "AI Motion Design", "category": "profile"},
    {"id": "profile.events", "label": "AI Events", "category": "profile"},
    {"id": "profile.custom", "label": "AI Custom", "category": "profile"},
    {"id": "engine.multicam_sync", "label": "Multi-Cam Audio Sync", "category": "engine"},
    {"id": "engine.subtitles_trilingual", "label": "Subtitles (UZ/RU/EN)", "category": "engine"},
    {"id": "engine.color_grading", "label": "Color Look Engine", "category": "engine"},
    {"id": "engine.creative_memory", "label": "Hybrid Creative Memory", "category": "engine"},
]
VALID_CAP_IDS = {item["id"] for item in CAPABILITY_CATALOG}

settings = load_settings()
SessionFactory = build_session_factory(settings.database_url)

app = FastAPI(title="Studio AI Cloud API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Webhook-Signature",
        "Stripe-Signature",
    ],
)


def get_db() -> Session:
    db = SessionFactory()
    try:
        yield db
    finally:
        db.close()


def _record_audit(
    db: Session,
    actor_id: str,
    action: str,
    target_id: str,
    meta: dict[str, Any],
) -> None:
    db.add(
        AuditEventRow(
            event_id=uuid.uuid4().hex,
            actor_account_id=actor_id,
            action=action,
            target_id=target_id,
            metadata_json=json.dumps(meta),
            created_at=int(time.time()),
        )
    )


def _validate_release_url(raw_url: str) -> str:
    cleaned = raw_url.strip()
    if cleaned.startswith("/downloads/"):
        if ".." in cleaned or "\\" in cleaned or "//" in cleaned:
            raise HTTPException(status_code=400, detail="Invalid relative download path.")
        return cleaned
    parsed = urlsplit(cleaned)
    if parsed.scheme == "https" and parsed.netloc:
        return cleaned
    raise HTTPException(
        status_code=400,
        detail="Release download_url must use https:// or a /downloads/ relative path.",
    )


def _current_account(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> AccountRow:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    raw_token = authorization.removeprefix("Bearer ").strip()
    sess = db.get(SessionRow, hash_token(raw_token))
    if sess is None or sess.revoked or sess.expires_at <= int(time.time()):
        raise HTTPException(status_code=401, detail="Session invalid or expired.")
    account = db.get(AccountRow, sess.account_id)
    if account is None:
        raise HTTPException(status_code=401, detail="Account not found.")
    return account


def _require_staff(account: AccountRow = Depends(_current_account)) -> AccountRow:
    if account.role not in {"staff", "owner"}:
        raise HTTPException(status_code=403, detail="Staff or Owner permissions required.")
    return account


def _require_owner(account: AccountRow = Depends(_current_account)) -> AccountRow:
    if account.role != "owner":
        raise HTTPException(status_code=403, detail="Owner permissions required.")
    return account


class RegisterBody(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginBody(BaseModel):
    email: str
    password: str


class GoogleAuthBody(BaseModel):
    id_token: str


class DeviceClaimBody(BaseModel):
    device_id: str = Field(min_length=8, max_length=128)
    device_name: str = Field(default="Windows Workstation", max_length=120)


class ActivateBody(BaseModel):
    activation_key: str = Field(min_length=10, max_length=64)
    device_id: str = Field(min_length=8, max_length=128)
    device_name: str = Field(default="Windows Workstation", max_length=120)


class FeatureSelectionBody(BaseModel):
    features: list[str]


class AdminCreateSubBody(BaseModel):
    account_id: str
    plan: Literal["monthly", "yearly"] = "yearly"
    days: int = Field(default=365, ge=1, le=1825)
    max_devices: int = Field(default=2, ge=1, le=10)
    addon_packs: int = Field(default=0, ge=0, le=3)
    ai_credits: int = Field(default=200, ge=0, le=10000)
    payment_reference: str = Field(min_length=3, max_length=128)


class AiRouteBody(BaseModel):
    profile_id: str
    clip_count: int = Field(ge=1)
    camera_count: int = Field(default=1, ge=1)
    has_transcript: bool = False


class ForgotPasswordBody(BaseModel):
    email: str = Field(min_length=5, max_length=255)


class ResetPasswordBody(BaseModel):
    token: str = Field(min_length=12, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailBody(BaseModel):
    token: str = Field(min_length=12, max_length=256)


class PublishReleaseBody(BaseModel):
    channel: Literal["stable", "beta"] = "stable"
    version: str = Field(min_length=3, max_length=32)
    download_url: str = Field(min_length=8, max_length=512)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(default=0, ge=0)


class StaffRoleBody(BaseModel):
    account_id: str = Field(min_length=4, max_length=64)
    role: Literal["customer", "staff"]


def _issue_session(db: Session, account: AccountRow) -> dict[str, Any]:
    now = int(time.time())
    raw = secrets.token_urlsafe(32)
    db.add(
        SessionRow(
            session_hash=hash_token(raw),
            account_id=account.account_id,
            expires_at=now + 7 * 24 * 3600,
            revoked=False,
            created_at=now,
        )
    )
    db.commit()
    return {
        "access_token": raw,
        "account": {
            "account_id": account.account_id,
            "email": account.email,
            "full_name": account.full_name,
            "role": account.role,
        },
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "studio-ai-cloud", "version": "1.0.0"}


@app.post("/api/v1/auth/register")
def register(body: RegisterBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().casefold()
    existing = db.scalar(select(AccountRow).where(AccountRow.email == email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email already registered.")
    now = int(time.time())
    account = AccountRow(
        account_id=uuid.uuid4().hex,
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role="customer",
        email_verified=False,
        created_at=now,
    )
    db.add(account)
    _record_audit(db, account.account_id, "auth.register", account.account_id, {"email": email})
    return _issue_session(db, account)


@app.post("/api/v1/auth/login")
def login(body: LoginBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().casefold()
    account = db.scalar(select(AccountRow).where(AccountRow.email == email))
    if account is None or not verify_password(body.password, account.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    return _issue_session(db, account)


@app.post("/api/v1/auth/google")
async def login_google(body: GoogleAuthBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        info = await verify_google_id_token(body.id_token, settings.google_client_id)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    email = str(info["email"]).strip().casefold()
    sub = str(info["sub"]).strip()
    is_verified = bool(info.get("email_verified", False))
    should_be_owner = is_verified and email == settings.owner_email
    account = db.scalar(select(AccountRow).where(AccountRow.email == email))
    if account is None:
        account = AccountRow(
            account_id=uuid.uuid4().hex,
            email=email,
            full_name=str(info.get("name") or email.split("@")[0])[:120],
            password_hash=hash_password(secrets.token_urlsafe(24)),
            google_sub=sub,
            role="owner" if should_be_owner else "customer",
            email_verified=is_verified,
            created_at=int(time.time()),
        )
        db.add(account)
        _record_audit(db, account.account_id, "auth.google_register", account.account_id, {})
    else:
        if is_verified:
            account.email_verified = True
        if should_be_owner and account.role != "owner":
            account.role = "owner"
            _record_audit(db, account.account_id, "owner.promoted", account.account_id, {})
    return _issue_session(db, account)


@app.post("/api/v1/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization.removeprefix("Bearer ").strip()
        sess = db.get(SessionRow, hash_token(raw_token))
        if sess is not None:
            sess.revoked = True
            _record_audit(db, account.account_id, "auth.logout", account.account_id, {})
            db.commit()
    return {"ok": True}


@app.post("/api/v1/auth/verify-email/request")
def request_email_verification(
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = int(time.time())
    raw = secrets.token_urlsafe(24)
    db.add(
        AuthTokenRow(
            token_hash=hash_token(raw),
            account_id=account.account_id,
            purpose="verify_email",
            expires_at=now + 3600,
            consumed=False,
            created_at=now,
        )
    )
    _record_audit(db, account.account_id, "auth.verify_email_requested", account.account_id, {})
    db.commit()
    resp: dict[str, Any] = {"ok": True, "expires_in_seconds": 3600}
    if settings.dev_return_tokens:
        resp["verification_token"] = raw
    return resp


@app.post("/api/v1/auth/verify-email")
def confirm_email_verification(
    body: VerifyEmailBody,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = int(time.time())
    row = db.get(AuthTokenRow, hash_token(body.token.strip()))
    if row is None or row.purpose != "verify_email" or row.consumed or row.expires_at <= now:
        raise HTTPException(status_code=400, detail="Verification token invalid or expired.")
    account = db.get(AccountRow, row.account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    row.consumed = True
    account.email_verified = True
    if account.email == settings.owner_email and account.role != "owner":
        account.role = "owner"
        _record_audit(db, account.account_id, "owner.promoted", account.account_id, {})
    _record_audit(db, account.account_id, "auth.email_verified", account.account_id, {})
    db.commit()
    return {"ok": True, "email_verified": True}


@app.post("/api/v1/auth/password/forgot")
def forgot_password(body: ForgotPasswordBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().casefold()
    account = db.scalar(select(AccountRow).where(AccountRow.email == email))
    if account is None:
        return {"ok": True, "expires_in_seconds": 1800}
    now = int(time.time())
    raw = secrets.token_urlsafe(24)
    db.add(
        AuthTokenRow(
            token_hash=hash_token(raw),
            account_id=account.account_id,
            purpose="reset_password",
            expires_at=now + 1800,
            consumed=False,
            created_at=now,
        )
    )
    _record_audit(db, account.account_id, "auth.password_reset_requested", account.account_id, {})
    db.commit()
    resp: dict[str, Any] = {"ok": True, "expires_in_seconds": 1800}
    if settings.dev_return_tokens:
        resp["reset_token"] = raw
    return resp


@app.post("/api/v1/auth/password/reset")
def reset_password(body: ResetPasswordBody, db: Session = Depends(get_db)) -> dict[str, Any]:
    now = int(time.time())
    row = db.get(AuthTokenRow, hash_token(body.token.strip()))
    if row is None or row.purpose != "reset_password" or row.consumed or row.expires_at <= now:
        raise HTTPException(status_code=400, detail="Reset token invalid or expired.")
    account = db.get(AccountRow, row.account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    row.consumed = True
    account.password_hash = hash_password(body.new_password)
    _record_audit(db, account.account_id, "auth.password_reset", account.account_id, {})
    db.commit()
    return {"ok": True}


@app.get("/api/v1/me")
def me(account: AccountRow = Depends(_current_account)) -> dict[str, Any]:
    return {
        "account_id": account.account_id,
        "email": account.email,
        "full_name": account.full_name,
        "role": account.role,
        "email_verified": account.email_verified,
    }


@app.get("/api/v1/catalog/capabilities")
def capabilities_catalog() -> dict[str, Any]:
    return {
        "trial_days": settings.trial_days,
        "yearly_price_usd": settings.yearly_price_usd,
        "base_slots": settings.base_feature_slots,
        "addon_slot_increment": 3,
        "max_slots": settings.max_feature_slots,
        "capabilities": CAPABILITY_CATALOG,
    }


@app.post("/api/v1/licenses/trial/claim")
def claim_trial(
    body: DeviceClaimBody,
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.get(TrialClaimRow, account.account_id)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Three-day trial already claimed.")
    now = int(time.time())
    expires_at = now + TRIAL_SECONDS
    db.add(
        TrialClaimRow(
            account_id=account.account_id,
            device_id=body.device_id,
            started_at=now,
            expires_at=expires_at,
        )
    )
    token = sign_entitlement(
        private_pem=settings.ed25519_private_pem,
        key_id=settings.ed25519_key_id,
        account_id=account.account_id,
        device_id=body.device_id,
        plan="trial",
        issued_at=now,
        expires_at=expires_at,
        features=tuple(item["id"] for item in CAPABILITY_CATALOG[:3]),
        max_slots=3,
        ai_credits_remaining=10,
        ai_credits_carryover=False,
    )
    _record_audit(db, account.account_id, "license.trial_claim", body.device_id, {})
    db.commit()
    return {"plan": "trial", "trial_days": 3, "expires_at": expires_at, "token": token}


@app.get("/api/v1/me/subscription")
def my_subscription(
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.scalar(
        select(SubscriptionRow)
        .where(SubscriptionRow.account_id == account.account_id)
        .order_by(SubscriptionRow.created_at.desc())
    )
    if sub is None:
        return {"subscription": None}
    return {
        "subscription": {
            "subscription_id": sub.subscription_id,
            "plan": sub.plan,
            "price_usd": sub.price_usd,
            "status": sub.status,
            "expires_at": sub.expires_at,
            "max_devices": sub.max_devices,
            "max_slots": sub.max_slots,
            "selected_features": json.loads(sub.selected_features_json),
            "ai_credits_remaining": sub.ai_credits_remaining,
            "ai_credits_carryover": sub.ai_credits_carryover,
        }
    }


@app.put("/api/v1/me/entitlements/selection")
def select_features(
    body: FeatureSelectionBody,
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.scalar(
        select(SubscriptionRow)
        .where(
            SubscriptionRow.account_id == account.account_id,
            SubscriptionRow.status == "active",
        )
        .order_by(SubscriptionRow.created_at.desc())
    )
    if sub is None:
        raise HTTPException(status_code=404, detail="No active paid subscription.")
    clean = list(dict.fromkeys(f.strip() for f in body.features if f.strip()))
    unknown = [f for f in clean if f not in VALID_CAP_IDS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown capability IDs: {unknown}")
    if len(clean) > sub.max_slots:
        raise HTTPException(status_code=400, detail=f"Limit is {sub.max_slots} features.")
    sub.selected_features_json = json.dumps(clean)
    _record_audit(
        db,
        account.account_id,
        "entitlement.select",
        sub.subscription_id,
        {"features": clean},
    )
    db.commit()
    return {"selected_features": clean, "max_slots": sub.max_slots}


@app.get("/api/v1/me/devices")
def list_my_devices(
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.scalar(
        select(SubscriptionRow)
        .where(SubscriptionRow.account_id == account.account_id)
        .order_by(SubscriptionRow.created_at.desc())
    )
    if sub is None:
        return {"devices": []}
    rows = db.scalars(
        select(DeviceRow).where(DeviceRow.subscription_id == sub.subscription_id)
    ).all()
    return {
        "devices": [
            {
                "device_id": d.device_id,
                "device_name": d.device_name,
                "status": d.status,
                "activated_at": d.activated_at,
                "last_seen_at": d.last_seen_at,
            }
            for d in rows
        ]
    }


@app.post("/api/v1/me/devices/{device_id}/deactivate")
def deactivate_my_device(
    device_id: str,
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.scalar(
        select(SubscriptionRow)
        .where(SubscriptionRow.account_id == account.account_id)
        .order_by(SubscriptionRow.created_at.desc())
    )
    if sub is None:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    dev = db.get(DeviceRow, (sub.subscription_id, device_id))
    if dev is None:
        raise HTTPException(status_code=404, detail="Device not found.")
    dev.status = "deactivated"
    _record_audit(db, account.account_id, "device.deactivate", device_id, {})
    db.commit()
    return {"ok": True, "device_id": device_id}


@app.post("/api/v1/licenses/activate")
def activate_license(
    body: ActivateBody,
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    normalized = "".join(c for c in body.activation_key.upper() if c.isalnum())
    key_hash = hashlib.sha256(normalized.encode("ascii")).hexdigest()
    sub = db.scalar(select(SubscriptionRow).where(SubscriptionRow.activation_key_hash == key_hash))
    now = int(time.time())
    if sub is None or sub.account_id != account.account_id:
        raise HTTPException(status_code=400, detail="Invalid activation key for this account.")
    if sub.status != "active" or sub.expires_at <= now:
        raise HTTPException(status_code=400, detail="Subscription inactive or expired.")
    dev = db.get(DeviceRow, (sub.subscription_id, body.device_id))
    if dev is None or dev.status != "active":
        active_devs = db.scalars(
            select(DeviceRow).where(
                DeviceRow.subscription_id == sub.subscription_id,
                DeviceRow.status == "active",
            )
        ).all()
        if len(active_devs) >= sub.max_devices:
            raise HTTPException(status_code=409, detail="Device seat limit reached.")
        if dev is None:
            db.add(
                DeviceRow(
                    subscription_id=sub.subscription_id,
                    device_id=body.device_id,
                    device_name=body.device_name,
                    activated_at=now,
                    last_seen_at=now,
                    status="active",
                )
            )
        else:
            dev.status = "active"
            dev.last_seen_at = now
    else:
        dev.last_seen_at = now

    features = tuple(json.loads(sub.selected_features_json))
    token = sign_entitlement(
        private_pem=settings.ed25519_private_pem,
        key_id=settings.ed25519_key_id,
        account_id=account.account_id,
        device_id=body.device_id,
        plan=sub.plan,
        issued_at=now,
        expires_at=sub.expires_at,
        features=features,
        max_slots=sub.max_slots,
        ai_credits_remaining=sub.ai_credits_remaining,
        ai_credits_carryover=sub.ai_credits_carryover,
    )
    _record_audit(db, account.account_id, "license.activate", body.device_id, {})
    db.commit()
    return {"status": "active", "token": token}


def _apply_verified_payment(
    db: Session,
    *,
    event_id: str,
    provider: str,
    account_id: str,
    amount_usd: int,
    credits_delta: int,
) -> dict[str, Any]:
    if db.get(PaymentEventRow, event_id) is not None:
        return {"ok": True, "idempotent": True}
    now = int(time.time())
    db.add(
        PaymentEventRow(
            provider_event_id=event_id,
            provider=provider,
            account_id=account_id,
            amount_usd=amount_usd,
            status="verified",
            processed_at=now,
        )
    )
    sub = db.scalar(
        select(SubscriptionRow)
        .where(SubscriptionRow.account_id == account_id, SubscriptionRow.status == "active")
        .order_by(SubscriptionRow.created_at.desc())
    )
    if sub is not None:
        sub.expires_at = max(sub.expires_at, now) + 365 * 24 * 3600
        # Carry over existing unused AI credits when renewing
        sub.ai_credits_remaining = sub.ai_credits_remaining + credits_delta
    _record_audit(
        db,
        "payment_webhook",
        "billing.verified",
        event_id,
        {"account_id": account_id, "provider": provider},
    )
    db.commit()
    return {"ok": True, "idempotent": False, "credits_carried_over": True}


async def _read_click_params(request: Request) -> dict[str, str]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    content_type = request.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="Invalid payload object.")
        return {str(k): "" if v is None else str(v) for k, v in data.items()}
    parsed = parse_qs(raw_body, keep_blank_values=True)
    return {k: vals[0] if vals else "" for k, vals in parsed.items()}


@app.get("/api/v1/billing/providers")
def billing_providers() -> dict[str, Any]:
    return build_providers_summary(
        click_service_id=settings.click_service_id,
        click_merchant_id=settings.click_merchant_id,
        click_secret_key=settings.click_secret_key,
        payme_merchant_id=settings.payme_merchant_id,
        payme_merchant_key=settings.payme_merchant_key,
        stripe_webhook_secret=settings.stripe_webhook_secret,
        yearly_price_usd=settings.yearly_price_usd,
        addon_pack_price_usd=settings.addon_pack_price_usd,
    )


@app.post("/api/v1/webhooks/click/prepare")
async def click_prepare_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    params = await _read_click_params(request)
    valid = verify_click_signature(
        click_trans_id=params.get("click_trans_id", ""),
        service_id=params.get("service_id", ""),
        secret_key=settings.click_secret_key,
        merchant_trans_id=params.get("merchant_trans_id", ""),
        amount=params.get("amount", ""),
        action=params.get("action", ""),
        sign_time=params.get("sign_time", ""),
        supplied_sign=params.get("sign_string", ""),
    )
    if not valid or params.get("action") != "0":
        return {"error": -1, "error_note": "SIGN CHECK FAILED"}
    account_id = params.get("merchant_trans_id", "").strip()
    if db.get(AccountRow, account_id) is None:
        return {"error": -5, "error_note": "User does not exist"}
    prepare_id = abs(hash(f"{params.get('click_trans_id')}:{account_id}")) % 1_000_000_000
    return {
        "click_trans_id": params.get("click_trans_id", ""),
        "merchant_trans_id": account_id,
        "merchant_prepare_id": prepare_id,
        "error": 0,
        "error_note": "Success",
    }


@app.post("/api/v1/webhooks/click/complete")
async def click_complete_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    params = await _read_click_params(request)
    valid = verify_click_signature(
        click_trans_id=params.get("click_trans_id", ""),
        service_id=params.get("service_id", ""),
        secret_key=settings.click_secret_key,
        merchant_trans_id=params.get("merchant_trans_id", ""),
        merchant_prepare_id=params.get("merchant_prepare_id", ""),
        amount=params.get("amount", ""),
        action=params.get("action", ""),
        sign_time=params.get("sign_time", ""),
        supplied_sign=params.get("sign_string", ""),
    )
    if not valid or params.get("action") != "1":
        return {"error": -1, "error_note": "SIGN CHECK FAILED"}
    account_id = params.get("merchant_trans_id", "").strip()
    if db.get(AccountRow, account_id) is None:
        return {"error": -5, "error_note": "User does not exist"}
    if params.get("error", "0") != "0":
        return {"error": -9, "error_note": "Transaction cancelled"}
    event_id = f"click:{params.get('click_trans_id', '').strip()}"
    _apply_verified_payment(
        db,
        event_id=event_id,
        provider="click",
        account_id=account_id,
        amount_usd=settings.yearly_price_usd,
        credits_delta=200,
    )
    return {
        "click_trans_id": params.get("click_trans_id", ""),
        "merchant_trans_id": account_id,
        "merchant_confirm_id": params.get("merchant_prepare_id", ""),
        "error": 0,
        "error_note": "Success",
    }


@app.post("/api/v1/webhooks/payme")
async def payme_jsonrpc_webhook(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not verify_payme_basic_auth(authorization, settings.payme_merchant_key):
        return {
            "error": {"code": -32504, "message": "Insufficient privileges to perform method"},
            "id": None,
        }
    try:
        rpc = await request.json()
    except (ValueError, TypeError):
        return {"error": {"code": -32700, "message": "Parse error"}, "id": None}
    req_id = rpc.get("id")
    method = str(rpc.get("method", ""))
    params = rpc.get("params") or {}
    now_ms = int(time.time() * 1000)
    if method == "CheckPerformTransaction":
        account_id = str((params.get("account") or {}).get("account_id", "")).strip()
        if not account_id or db.get(AccountRow, account_id) is None:
            return {"error": {"code": -31050, "message": "Account not found"}, "id": req_id}
        return {"result": {"allow": True}, "id": req_id}
    if method == "CreateTransaction":
        tx_id = str(params.get("id", "")).strip()
        account_id = str((params.get("account") or {}).get("account_id", "")).strip()
        if not tx_id or not account_id or db.get(AccountRow, account_id) is None:
            return {"error": {"code": -31050, "message": "Account not found"}, "id": req_id}
        return {
            "result": {"create_time": now_ms, "transaction": tx_id, "state": 1},
            "id": req_id,
        }
    if method == "PerformTransaction":
        tx_id = str(params.get("id", "")).strip()
        account_id = str((params.get("account") or {}).get("account_id", "")).strip()
        if not tx_id:
            return {"error": {"code": -31003, "message": "Transaction not found"}, "id": req_id}
        if account_id:
            _apply_verified_payment(
                db,
                event_id=f"payme:{tx_id}",
                provider="payme",
                account_id=account_id,
                amount_usd=settings.yearly_price_usd,
                credits_delta=200,
            )
        return {
            "result": {"transaction": tx_id, "perform_time": now_ms, "state": 2},
            "id": req_id,
        }
    if method == "CancelTransaction":
        tx_id = str(params.get("id", "")).strip()
        return {
            "result": {"transaction": tx_id, "cancel_time": now_ms, "state": -1},
            "id": req_id,
        }
    if method == "CheckTransaction":
        tx_id = str(params.get("id", "")).strip()
        row = db.get(PaymentEventRow, f"payme:{tx_id}")
        state = 2 if row is not None else 1
        return {
            "result": {
                "create_time": now_ms,
                "perform_time": row.processed_at * 1000 if row is not None else 0,
                "cancel_time": 0,
                "transaction": tx_id,
                "state": state,
                "reason": None,
            },
            "id": req_id,
        }
    return {"error": {"code": -32601, "message": "Method not found"}, "id": req_id}


@app.post("/api/v1/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    if not verify_stripe_signature(raw_body, stripe_signature, settings.stripe_webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid Stripe webhook signature.")
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe JSON payload.") from exc
    event_id = str(event.get("id", "")).strip()
    event_type = str(event.get("type", "")).strip()
    data_obj = (event.get("data") or {}).get("object") or {}
    metadata = data_obj.get("metadata") or {}
    raw_account_id = metadata.get("account_id") or data_obj.get("client_reference_id") or ""
    account_id = str(raw_account_id).strip()
    if event_type not in {"checkout.session.completed", "invoice.paid"}:
        return {"ok": True, "ignored": True, "type": event_type}
    if not event_id or not account_id:
        raise HTTPException(status_code=400, detail="Missing Stripe event id or account_id.")
    amount_cents = int(data_obj.get("amount_total") or data_obj.get("amount_paid") or 1900)
    credits_delta = int(metadata.get("credits") or 200)
    return _apply_verified_payment(
        db,
        event_id=f"stripe:{event_id}",
        provider="stripe",
        account_id=account_id,
        amount_usd=max(0, amount_cents // 100),
        credits_delta=credits_delta,
    )


@app.post("/api/v1/webhooks/payments/{provider}")
async def payment_webhook(
    provider: str,
    request: Request,
    x_webhook_signature: str = Header(default=""),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    if not verify_hmac_signature(raw_body, settings.payment_webhook_secret, x_webhook_signature):
        raise HTTPException(status_code=401, detail="Invalid payment webhook signature.")
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload.") from exc
    event_id = str(payload.get("event_id", "")).strip()
    account_id = str(payload.get("account_id", "")).strip()
    if not event_id or not account_id:
        raise HTTPException(status_code=400, detail="Missing event_id or account_id.")
    amount_usd = int(payload.get("amount_usd", settings.yearly_price_usd))
    credits_delta = int(payload.get("credits", 200))
    return _apply_verified_payment(
        db,
        event_id=event_id,
        provider=provider,
        account_id=account_id,
        amount_usd=amount_usd,
        credits_delta=credits_delta,
    )


@app.post("/api/v1/ai/route")
def route_ai_workspace(
    body: AiRouteBody,
    account: AccountRow = Depends(_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.scalar(
        select(SubscriptionRow)
        .where(SubscriptionRow.account_id == account.account_id, SubscriptionRow.status == "active")
        .order_by(SubscriptionRow.created_at.desc())
    )
    credits = sub.ai_credits_remaining if sub is not None else 0
    cost = 2 if body.clip_count < 15 else 6
    tier = "hybrid_ai" if credits >= cost else "deterministic_local"
    return {
        "profile_id": body.profile_id,
        "tier": tier,
        "estimated_credits": cost if tier != "deterministic_local" else 0,
        "credits_remaining": credits,
    }


@app.get("/api/v1/admin/subscriptions")
def admin_list_subs(
    _staff: AccountRow = Depends(_require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.scalars(select(SubscriptionRow).order_by(SubscriptionRow.created_at.desc())).all()
    return {
        "subscriptions": [
            {
                "subscription_id": r.subscription_id,
                "account_id": r.account_id,
                "plan": r.plan,
                "price_usd": r.price_usd,
                "status": r.status,
                "max_devices": r.max_devices,
                "max_slots": r.max_slots,
                "ai_credits_remaining": r.ai_credits_remaining,
                "expires_at": r.expires_at,
            }
            for r in rows
        ]
    }


@app.post("/api/v1/admin/subscriptions")
def admin_create_sub(
    body: AdminCreateSubBody,
    staff: AccountRow = Depends(_require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = int(time.time())
    groups = [
        "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(5))
        for _ in range(5)
    ]
    activation_key = "KP-" + "-".join(groups)
    key_hash = hashlib.sha256(activation_key.replace("-", "").encode("ascii")).hexdigest()
    sub = SubscriptionRow(
        subscription_id=uuid.uuid4().hex,
        account_id=body.account_id,
        plan=body.plan,
        price_usd=settings.yearly_price_usd if body.plan == "yearly" else 5,
        activation_key_hash=key_hash,
        status="active",
        expires_at=now + body.days * 86400,
        max_devices=body.max_devices,
        max_slots=min(12, 3 + body.addon_packs * 3),
        selected_features_json="[]",
        ai_credits_remaining=body.ai_credits,
        ai_credits_carryover=True,
        payment_reference=body.payment_reference,
        created_at=now,
    )
    db.add(sub)
    _record_audit(db, staff.account_id, "admin.create_subscription", sub.subscription_id, {})
    db.commit()
    return {"subscription_id": sub.subscription_id, "activation_key": activation_key}


@app.post("/api/v1/admin/subscriptions/{subscription_id}/revoke")
def admin_revoke_sub(
    subscription_id: str,
    staff: AccountRow = Depends(_require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.get(SubscriptionRow, subscription_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    sub.status = "revoked"
    _record_audit(db, staff.account_id, "admin.revoke_subscription", subscription_id, {})
    db.commit()
    return {"ok": True, "subscription_id": subscription_id}


@app.post("/api/v1/admin/subscriptions/{subscription_id}/rotate-key")
def admin_rotate_key(
    subscription_id: str,
    staff: AccountRow = Depends(_require_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = db.get(SubscriptionRow, subscription_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    groups = [
        "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(5))
        for _ in range(5)
    ]
    new_key = "KP-" + "-".join(groups)
    sub.activation_key_hash = hashlib.sha256(
        new_key.replace("-", "").encode("ascii")
    ).hexdigest()
    _record_audit(db, staff.account_id, "admin.rotate_subscription_key", subscription_id, {})
    db.commit()
    return {"subscription_id": subscription_id, "activation_key": new_key}


@app.post("/api/v1/admin/staff/role")
def owner_set_staff_role(
    body: StaffRoleBody,
    owner: AccountRow = Depends(_require_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = db.get(AccountRow, body.account_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    if target.role == "owner":
        raise HTTPException(status_code=400, detail="Cannot downgrade owner role via API.")
    target.role = body.role
    _record_audit(
        db, owner.account_id, "owner.set_role", target.account_id, {"role": body.role}
    )
    db.commit()
    return {"ok": True, "account_id": target.account_id, "role": target.role}


@app.get("/api/v1/releases/latest")
def latest_release(
    channel: Literal["stable", "beta"] = "stable",
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rel = db.scalar(
        select(ReleaseRow)
        .where(ReleaseRow.channel == channel)
        .order_by(ReleaseRow.published_at.desc())
    )
    if rel is None:
        return {
            "channel": channel,
            "version": "1.0.0",
            "download_url": "/downloads/StudioAI-Setup-1.0.0.exe",
            "sha256": "pending-release-signing",
            "size_bytes": 0,
            "published_at": 0,
        }
    return {
        "release_id": rel.release_id,
        "channel": rel.channel,
        "version": rel.version,
        "download_url": rel.download_url,
        "sha256": rel.sha256,
        "size_bytes": rel.size_bytes,
        "published_at": rel.published_at,
    }


@app.post("/api/v1/admin/releases")
def owner_publish_release(
    body: PublishReleaseBody,
    owner: AccountRow = Depends(_require_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = int(time.time())
    rel = ReleaseRow(
        release_id=uuid.uuid4().hex,
        channel=body.channel,
        version=body.version.strip(),
        download_url=_validate_release_url(body.download_url),
        sha256=body.sha256.strip().lower(),
        size_bytes=body.size_bytes,
        signed_manifest_json="{}",
        published_at=now,
    )
    db.add(rel)
    _record_audit(
        db,
        owner.account_id,
        "owner.publish_release",
        rel.release_id,
        {"version": rel.version, "channel": rel.channel},
    )
    db.commit()
    return {"ok": True, "release_id": rel.release_id, "version": rel.version}


@app.get("/api/v1/admin/audit-events")
def admin_audit_events(
    _owner: AccountRow = Depends(_require_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.scalars(
        select(AuditEventRow).order_by(AuditEventRow.created_at.desc()).limit(200)
    ).all()
    return {
        "events": [
            {
                "event_id": r.event_id,
                "actor_account_id": r.actor_account_id,
                "action": r.action,
                "target_id": r.target_id,
                "created_at": r.created_at,
            }
            for r in rows
        ]
    }
