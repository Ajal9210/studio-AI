"""Database-backed, multi-instance rate limiting for authentication endpoints.

Only request.client.host is used for the network bucket. Forwarded headers are
intentionally ignored until a trusted-proxy boundary is explicitly configured.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac

from fastapi import HTTPException, Request
from sqlalchemy import case, select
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
    window_seconds: int = 900,
) -> None:
    """Consume IP and optional account buckets atomically; reject over-limit calls."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_seconds)
    client_host = request.client.host if request.client else "unknown"
    raw_keys = [f"{action}:ip:{client_host}"]
    if subject:
        raw_keys.append(f"{action}:subject:{subject.strip().lower()}")

    table = AuthRateLimit.__table__
    dialect = db.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert if dialect == "sqlite" else None
    if insert is None:
        raise HTTPException(status_code=503, detail="Autentifikatsiya himoyasi vaqtincha ishlamayapti.")

    for raw_key in raw_keys:
        key_hash = _digest(raw_key)
        statement = insert(table).values(
            key_hash=key_hash,
            window_started_at=now,
            request_count=1,
        )
        excluded = statement.excluded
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
        if count > limit:
            retry_after = max(1, window_seconds)
            raise HTTPException(
                status_code=429,
                detail="Juda ko‘p urinish. Biroz kutib qayta urinib ko‘ring.",
                headers={"Retry-After": str(retry_after)},
            )
