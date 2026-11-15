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
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(licenses_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(devices_router, prefix=settings.api_prefix)
app.include_router(tasks_router, prefix=settings.api_prefix)


@app.on_event("startup")
def startup():
    if settings.environment == "production":
        if settings.session_secret_key == "local-development-only-change-before-deploy":
            raise RuntimeError("Production SESSION_SECRET_KEY must be set to a unique random value.")
        if bool(settings.google_client_id) != bool(settings.google_client_secret):
            raise RuntimeError("Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or neither.")
    initialize_development_schema()


@app.get("/", include_in_schema=False)
def root():
    return {"service": settings.app_name, "docs": "/docs" if settings.environment != "production" else None}
