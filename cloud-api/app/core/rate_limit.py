"""Database-backed, multi-instance rate limiting for authentication endpoints.

Client IP headers are deliberately not used: the deployment proxy chain must be
explicitly trusted before forwarded addresses can safely key security controls.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac

from fastapi import HTTPException, Request
from sqlalchemy import case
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
    request: Request,
    action: str,
    subject: str | None = None,
    *,
    limit: int = 10,
    global_limit: int = 1000,
    window_seconds: int = 900,
) -> None:
    """Consume a global safety bucket and, when supplied, a subject bucket."""
    del request  # Forwarded client IPs are not trusted in this deployment.
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_seconds)
    buckets = [(f"{action}:global", global_limit)]
    if subject:
        buckets.append((f"{action}:subject:{subject.strip().lower()}", limit))

    table = AuthRateLimit.__table__
    dialect = db.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert if dialect == "sqlite" else None
    if insert is None:
        raise HTTPException(status_code=503, detail="Autentifikatsiya himoyasi vaqtincha ishlamayapti.")

    for raw_key, bucket_limit in buckets:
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
        try:
            count = db.execute(statement).scalar_one()
            db.commit()
        except Exception:
            db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Autentifikatsiya himoyasi vaqtincha ishlamayapti.",
            )
        if count > bucket_limit:
            raise HTTPException(
                status_code=429,
                detail="Juda ko‘p urinish. Biroz kutib qayta urinib ko‘ring.",
                headers={"Retry-After": str(window_seconds)},
            )
