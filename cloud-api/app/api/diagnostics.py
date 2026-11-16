from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, Header
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.api.auth import SESSION_COOKIE, _current_session
from app.core.database import get_db
from app.models import ErrorReport

router = APIRouter(prefix="/diagnostics", tags=["desktop diagnostics"])


class DiagnosticReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_version: str = Field(min_length=1, max_length=32)
    platform: str = Field(min_length=1, max_length=32)
    error_code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z0-9_]+$")
    safe_message: str = Field(min_length=1, max_length=500)
    action: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("safe_message")
    @classmethod
    def validate_safe_message(cls, value: str) -> str:
        value = value.strip()
        lowered = value.lower()
        forbidden = ("c:\\", "/users/", "/home/", "bearer ", "password", "token=")
        if not value or any(item in lowered for item in forbidden):
            raise ValueError("Only privacy-safe diagnostic messages are accepted.")
        return value


@router.post("/report", status_code=201)
def submit_report(
    payload: DiagnosticReport,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    _, user = _current_session(authorization, session_cookie, db)
    report = ErrorReport(
        user_id=user.id,
        app_version=payload.app_version,
        platform=payload.platform.lower(),
        error_code=payload.error_code,
        safe_message=payload.safe_message,
        action=payload.action,
        fingerprint=payload.fingerprint,
    )
    db.add(report)
    db.commit()
    return {"accepted": True, "report_id": report.id}
