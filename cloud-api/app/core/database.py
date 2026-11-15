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
            columns = {column["name"] for column in inspect(engine).get_columns("users")}
            if "google_subject" not in columns:
                with engine.begin() as connection:
                    connection.execute(text("ALTER TABLE users ADD COLUMN google_subject VARCHAR(255)"))
                    connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_subject ON users (google_subject)"))
