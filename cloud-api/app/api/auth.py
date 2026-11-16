from datetime import datetime, timedelta, timezone
import secrets
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from authlib.integrations.starlette_client import OAuth
from app.core.database import get_db
from app.core.security import hash_password, verify_password, new_opaque_token, digest_token
from app.models import User, UserSession, EmailVerification, Subscription
from app.core.config import get_settings
from app.core.rate_limit import enforce_auth_rate_limit

router = APIRouter(prefix="/auth", tags=["authentication"])
SESSION_DAYS = 7
VERIFICATION_HOURS = 24
SESSION_COOKIE = "vanta_session"
oauth = OAuth()

def _google_configured() -> bool:
    settings = get_settings()
    return bool(settings.google_client_id and settings.google_client_secret)

def _google_client():
    if not _google_configured():
        raise HTTPException(status_code=503, detail="Google tezkor kirishi hali sozlanmagan.")
    settings = get_settings()
    return oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )

class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    display_name: str | None = Field(default=None, max_length=120)
    invite_code: str | None = Field(default=None, min_length=1, max_length=256)

class GoogleLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invite_code: str | None = Field(default=None, min_length=1, max_length=256)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=20, max_length=256)

def _has_valid_beta_invite(invite_code: str | None) -> bool:
    settings = get_settings()
    if settings.environment != "production":
        return True
    expected = settings.beta_invite_code
    supplied = invite_code or ""
    return bool(expected) and secrets.compare_digest(supplied, expected)


def _require_beta_invite(invite_code: str | None) -> None:
    if not _has_valid_beta_invite(invite_code):
        raise HTTPException(status_code=403, detail="Yopiq test uchun taklif kodi noto‘g‘ri yoki kiritilmagan.")


def _now():
    return datetime.now(timezone.utc)

def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

def _user_payload(user: User):
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "email_verified": user.email_verified_at is not None,
        "created_at": user.created_at,
    }

def _issue_session(db: Session, user: User):
    raw = new_opaque_token()
    expires = _now() + timedelta(days=SESSION_DAYS)
    db.add(UserSession(user_id=user.id, token_digest=digest_token(raw), expires_at=expires))
    return raw, expires

def _set_session_cookie(response: Response, raw: str):
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE, value=raw, httponly=True,
        secure=settings.environment == "production",
        samesite="strict", path="/api/v1", max_age=SESSION_DAYS * 24 * 60 * 60
    )

def _current_session(authorization: str | None, session_cookie: str | None, db: Session):
    raw = None
    if authorization and authorization.startswith("Bearer "):
        raw = authorization[7:].strip()
    elif session_cookie:
        raw = session_cookie
    if not raw:
        raise HTTPException(status_code=401, detail="Tizimga kirish talab qilinadi.")
    session = db.scalar(select(UserSession).where(
        UserSession.token_digest == digest_token(raw),
        UserSession.revoked_at.is_(None),
    ))
    if not session or _aware(session.expires_at) <= _now():
        raise HTTPException(status_code=401, detail="Sessiya tugagan yoki bekor qilingan.")
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Hisob faol emas.")
    return session, user

@router.get("/google/status")
def google_status():
    return {"enabled": _google_configured(), "provider": "Google", "method": "OpenID Connect"}

@router.get("/google/login")
async def google_login(request: Request, db: Session = Depends(get_db)):
    """Sign in an existing Google account; new production accounts need an invite."""
    enforce_auth_rate_limit(db, request, "google_login", limit=10)
    client = _google_client()
    return await client.authorize_redirect(request, get_settings().google_redirect_uri)


@router.post("/google/login")
async def google_login_with_invite(request: Request, payload: GoogleLoginRequest, db: Session = Depends(get_db)):
    """Validate a beta invite without putting the secret in a URL or OAuth query."""
    enforce_auth_rate_limit(db, request, "google_login", limit=10)
    if payload.invite_code:
        _require_beta_invite(payload.invite_code)
        request.session["google_beta_invite_authorized"] = True
    else:
        request.session.pop("google_beta_invite_authorized", None)
    client = _google_client()
    redirect = await client.authorize_redirect(request, get_settings().google_redirect_uri)
    return JSONResponse({"authorization_url": redirect.headers["location"]})

@router.get("/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    enforce_auth_rate_limit(db, request, "google_callback", limit=10)
    settings = get_settings()
    try:
        token = await _google_client().authorize_access_token(request)
        # Authlib validates and consumes the OAuth state before this point.
        # Keep only a signed, one-use authorization flag in the session cookie.
        beta_invite_authorized = request.session.pop("google_beta_invite_authorized", False)
        claims = token.get("userinfo")
        if not claims:
            raise HTTPException(status_code=401, detail="Google foydalanuvchi ma'lumotlari olinmadi.")
        email = str(claims.get("email") or "").strip().lower()
        subject = str(claims.get("sub") or "").strip()
        if not email or not subject or claims.get("email_verified") is not True:
            raise HTTPException(status_code=403, detail="Google email manzili tasdiqlanmagan.")
        user = db.scalar(select(User).where(User.google_subject == subject))
        if user is None:
            user = db.scalar(select(User).where(User.email == email))
            if user and user.google_subject and user.google_subject != subject:
                raise HTTPException(status_code=409, detail="Bu hisob boshqa Google profiliga bog‘langan.")
            if user is None:
                if settings.environment == "production" and not beta_invite_authorized:
                    raise HTTPException(status_code=403, detail="Yangi Google hisobi uchun yopiq test taklif kodi talab qilinadi.")
                user = User(
                    email=email,
                    password_hash=hash_password(new_opaque_token()),
                    display_name=str(claims.get("name") or "")[:120] or None,
                    email_verified_at=_now(),
                    google_subject=subject,
                )
                db.add(user)
                db.flush()
                db.add(Subscription(user_id=user.id, status="free", plan_code="starter", addon_count=0))
            else:
                user.google_subject = subject
                user.email_verified_at = user.email_verified_at or _now()
        if not user.is_active:
            raise HTTPException(status_code=403, detail="VANTA hisobi faol emas.")
        raw, _ = _issue_session(db, user)
        db.commit()
        response = RedirectResponse(url=f"{settings.frontend_base_url.rstrip('/')}/account?google=success", status_code=303)
        _set_session_cookie(response, raw)
        return response
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Google orqali kirish yakunlanmadi. Qayta urinib ko‘ring.") from exc

@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    enforce_auth_rate_limit(db, request, "register", email, limit=5)
    _require_beta_invite(payload.invite_code)
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Bu email allaqachon ro‘yxatdan o‘tgan.")
    try:
        user = User(email=email, password_hash=hash_password(payload.password),
                    display_name=(payload.display_name or "").strip() or None)
        db.add(user)
        db.flush()
        db.add(Subscription(user_id=user.id, status="free", plan_code="starter", addon_count=0))
        production = get_settings().environment == "production"
        raw = None
        if not production:
            raw = new_opaque_token()
            db.add(EmailVerification(
                user_id=user.id, token_digest=digest_token(raw),
                expires_at=_now() + timedelta(hours=VERIFICATION_HOURS)
            ))
        db.commit()
        response = {
            "user": _user_payload(user),
            "email_verification": {
                "required": not production,
                "delivery": "invite_code" if production else "disabled",
                "message": (
                    "Taklif kodi qabul qilindi. Yopiq test hisobi tayyor; email tasdiqlash hozircha talab qilinmaydi."
                    if production else
                    "Email yuborish provayderi tanlanmagan. Mahalliy sinov tokeni orqali tasdiqlang."
                )
            }
        }
        if raw is not None:
            response["development_verification_token"] = raw
        return response
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu email allaqachon ro‘yxatdan o‘tgan.")

@router.post("/verify-email")
def verify_email(payload: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    enforce_auth_rate_limit(db, request, "verify_email", limit=10)
    record = db.scalar(select(EmailVerification).where(
        EmailVerification.token_digest == digest_token(payload.token),
        EmailVerification.consumed_at.is_(None),
    ))
    if not record or _aware(record.expires_at) <= _now():
        raise HTTPException(status_code=400, detail="Tasdiqlash tokeni noto‘g‘ri yoki muddati tugagan.")
    user = db.get(User, record.user_id)
    if not user:
        raise HTTPException(status_code=400, detail="Hisob topilmadi.")
    now = _now()
    user.email_verified_at = now
    record.consumed_at = now
    db.commit()
    return {"verified": True, "user_id": user.id}

@router.post("/login")
def login(payload: LoginRequest, response: Response, request: Request, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    enforce_auth_rate_limit(db, request, "login", email, limit=10)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=401, detail="Email yoki parol noto‘g‘ri.")
    raw, expires = _issue_session(db, user)
    db.commit()
    _set_session_cookie(response, raw)
    return {
        "authenticated": True, "expires_at": expires,
        "user": _user_payload(user), "email_verified": user.email_verified_at is not None,
    }

@router.get("/me")
def me(authorization: str | None = Header(default=None),
       session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
       db: Session = Depends(get_db)):
    _, user = _current_session(authorization, session_cookie, db)
    return _user_payload(user)

@router.post("/logout")
def logout(response: Response,
           authorization: str | None = Header(default=None),
           session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
           db: Session = Depends(get_db)):
    session, _ = _current_session(authorization, session_cookie, db)
    session.revoked_at = _now()
    db.commit()
    response.delete_cookie(key=SESSION_COOKIE, path="/api/v1", httponly=True, samesite="strict")
    return {"logged_out": True}



@router.post("/desktop/login")
def desktop_login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Issue a revocable 12-hour bearer session for the installed desktop app."""
    email = str(payload.email).strip().lower()
    enforce_auth_rate_limit(db, request, "desktop_login", email, limit=10)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    raw = new_opaque_token()
    expires = _now() + timedelta(hours=12)
    db.add(UserSession(user_id=user.id, token_digest=digest_token(raw), expires_at=expires))
    db.commit()
    return {
        "authenticated": True,
        "token_type": "Bearer",
        "access_token": raw,
        "expires_at": expires,
        "user": _user_payload(user),
    }
