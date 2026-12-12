from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from app.core.database import get_engine
from app.core.config import get_settings

router = APIRouter(tags=["system"])

@router.get("/health", summary="API holati")
def health():
    settings = get_settings()
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


@router.get("/ready", summary="API va ma’lumotlar bazasi tayyorligi")
def readiness():
    """Return ready only when the configured database accepts a simple query."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Ma’lumotlar bazasi hozircha tayyor emas.") from exc
    return {"status": "ready", "service": get_settings().app_name}
