"""Persistent per-identity rate limiting for sensitive Cloud API endpoints.

Buckets are scoped to an account or verification-token identity. No client IP
is trusted here; Render's proxy trust boundary must be explicitly configured
before an IP-based bucket can be safely enabled.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac

from fastapi import HTTPException
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuthRateLimit


def _digest(value: str) -> str:
    secret = get_settings().session_secret_key.encode("utf-8")
    return hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()


def enforce_auth_rate_limit(
    db: Session,
    action: str,
    subject: str,
    *,
    limit: int = 10,
    window_seconds: int = 900,
) -> None:
    """Atomically consume a bucket scoped to an account or verification token.

    This helper is shared by auth, task-creation and device-management routes.
    """

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_seconds)
    table = AuthRateLimit.__table__
    dialect = db.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert if dialect == "sqlite" else None
    if insert is None:
        raise HTTPException(status_code=503, detail="Autentifikatsiya himoyasi vaqtincha ishlamayapti.")

    try:
        # Keep this small table bounded. The indexed retention cutoff is one day,
        # comfortably longer than the maximum authentication window.
        db.execute(delete(table).where(table.c.window_started_at < now - timedelta(days=1)))
        raw_key = f"{action}:subject:{subject.strip().lower()}"
        statement = insert(table).values(
            key_hash=_digest(raw_key),
            window_started_at=now,
            request_count=1,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.key_hash],
            set_={
                "window_started_at": case(
                    (table.c.window_started_at <= cutoff, now),
                    else_=table.c.window_started_at,
                ),
                "request_count": case(
                    (table.c.window_started_at <= cutoff, 1),
                    else_=table.c.request_count + 1,
                ),
            },
        ).returning(table.c.request_count)
        count = db.execute(statement).scalar_one()
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Autentifikatsiya himoyasi vaqtincha ishlamayapti.",
        ) from exc

    if count > limit:
        raise HTTPException(
            status_code=429,
            detail="Juda ko‘p urinish. Biroz kutib qayta urinib ko‘ring.",
            headers={"Retry-After": str(window_seconds)},
        )
