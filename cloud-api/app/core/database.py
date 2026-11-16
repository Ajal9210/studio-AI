from functools import lru_cache

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models import Base


@lru_cache
def get_engine():
    settings = get_settings()
    url = settings.database_url
    if not url:
        if settings.environment == "production":
            raise RuntimeError("Production DATABASE_URL must be configured.")
        url = "sqlite+pysqlite:///./vanta_dev.db"
    elif url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


@lru_cache
def get_session_factory():
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db():
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


def initialize_development_schema():
    settings = get_settings()
    if settings.environment != "production":
        engine = get_engine()
        Base.metadata.create_all(bind=engine)
        if engine.dialect.name == "sqlite":
            inspector = inspect(engine)
            user_columns = {column["name"] for column in inspector.get_columns("users")}
            task_columns = {column["name"] for column in inspector.get_columns("cloud_tasks")}
            with engine.begin() as connection:
                if "role" not in user_columns:
                    connection.execute(
                        text("ALTER TABLE users ADD COLUMN role VARCHAR(24) NOT NULL DEFAULT 'user'")
                    )
                    connection.execute(
                        text("CREATE INDEX IF NOT EXISTS ix_users_role ON users (role)")
                    )
                if "google_subject" not in user_columns:
                    connection.execute(
                        text("ALTER TABLE users ADD COLUMN google_subject VARCHAR(255)")
                    )
                    connection.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_subject "
                            "ON users (google_subject)"
                        )
                    )
                if "result" not in task_columns:
                    connection.execute(text("ALTER TABLE cloud_tasks ADD COLUMN result JSON"))
