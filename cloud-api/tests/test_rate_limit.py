from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.rate_limit import enforce_auth_rate_limit
from app.models import AuthRateLimit, Base


def test_persistent_rate_limit_survives_new_database_sessions_and_is_scoped():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        for _ in range(2):
            with factory() as db:
                enforce_auth_rate_limit(
                    db, "test.action", "account-one", limit=2, window_seconds=60
                )

        with factory() as db:
            with pytest.raises(HTTPException) as raised:
                enforce_auth_rate_limit(
                    db, "test.action", "account-one", limit=2, window_seconds=60
                )
            assert raised.value.status_code == 429
            assert raised.value.headers == {"Retry-After": "60"}

        # A different account and a different action have independent buckets.
        with factory() as db:
            enforce_auth_rate_limit(
                db, "test.action", "account-two", limit=2, window_seconds=60
            )
        with factory() as db:
            enforce_auth_rate_limit(
                db, "another.action", "account-one", limit=2, window_seconds=60
            )

        with factory() as db:
            assert db.query(AuthRateLimit).count() == 3
    finally:
        engine.dispose()
