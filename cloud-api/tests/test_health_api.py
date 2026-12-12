import pytest
from sqlalchemy import create_engine

from app.api import health


def test_readiness_returns_ready_when_database_accepts_query(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    monkeypatch.setattr(health, "get_engine", lambda: engine)
    try:
        result = health.readiness()
        assert result["status"] == "ready"
        assert result["service"]
    finally:
        engine.dispose()


def test_readiness_returns_503_when_database_is_unavailable(monkeypatch):
    def unavailable():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(health, "get_engine", unavailable)
    with pytest.raises(Exception) as error:
        health.readiness()
    assert getattr(error.value, "status_code", None) == 503
