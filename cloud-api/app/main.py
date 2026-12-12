from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from app.core.config import get_settings
from app.core.database import initialize_development_schema
from app.api.health import router as health_router
from app.api.licenses import router as licenses_router
from app.api.auth import router as auth_router
from app.api.devices import router as devices_router
from app.api.tasks import router as tasks_router
from app.api.admin import router as admin_router
from app.api.support import router as support_router
from app.api.diagnostics import router as diagnostics_router

settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Studio AI account, licensing and cloud task API",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret_key,
    same_site="lax",
    https_only=settings.environment == "production",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],
)
app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(licenses_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(devices_router, prefix=settings.api_prefix)
app.include_router(tasks_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)
app.include_router(support_router, prefix=settings.api_prefix)
app.include_router(diagnostics_router, prefix=settings.api_prefix)


@app.on_event("startup")
def startup():
    if settings.environment == "production":
        if not settings.database_url:
            raise RuntimeError("Production DATABASE_URL must be configured.")
        if (
            settings.session_secret_key == "local-development-only-change-before-deploy"
            or len(settings.session_secret_key) < 32
        ):
            raise RuntimeError("Production SESSION_SECRET_KEY must be a unique random value of at least 32 characters.")
        if len(settings.beta_invite_code) < 24:
            raise RuntimeError("Production BETA_INVITE_CODE must be a unique random value of at least 24 characters.")
        if bool(settings.google_client_id) != bool(settings.google_client_secret):
            raise RuntimeError("Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or neither.")
        if not settings.frontend_base_url.startswith("https://"):
            raise RuntimeError("Production FRONTEND_BASE_URL must use HTTPS.")
        if any(
            not origin.startswith("https://")
            or "localhost" in origin
            or "127.0.0.1" in origin
            for origin in settings.cors_origins
        ):
            raise RuntimeError("Production CORS_ORIGINS must contain HTTPS origins only, without localhost.")
        if settings.google_client_id and not settings.google_redirect_uri.startswith("https://"):
            raise RuntimeError("Production GOOGLE_REDIRECT_URI must use HTTPS.")
    initialize_development_schema()


@app.get("/", include_in_schema=False)
def root():
    return {"service": settings.app_name, "docs": "/docs" if settings.environment != "production" else None}
