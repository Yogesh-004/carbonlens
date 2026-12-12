from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL


def normalize_database_url(url: str) -> str:
    """Normalize bare ``postgresql://`` URLs (as issued by Supabase/Render)
    to the psycopg v3 dialect. SQLite URLs pass through unchanged."""
    parsed = make_url(url)
    # SQLAlchemy's default PostgreSQL driver is psycopg2; we standardize on
    # psycopg v3 (from requirements) unless a driver was chosen explicitly.
    if parsed.get_dialect().name == "postgresql" and parsed.get_dialect().driver in ("", "psycopg2"):
        parsed = parsed.set(drivername="postgresql+psycopg")
    return parsed.render_as_string(hide_password=False)


def engine_kwargs(url: str) -> dict:
    """Dialect-appropriate engine options.

    SQLite keeps the historical single-connection settings. PostgreSQL
    (Supabase) uses a small bounded pool with pre-ping + recycle and TLS
    required for non-local hosts (Supabase endpoints require sslmode=require
    unless the URL already specifies an sslmode)."""
    parsed = make_url(url)
    if parsed.get_dialect().name == "sqlite":
        return {"connect_args": {"check_same_thread": False}}
    kwargs: dict = {
        "pool_pre_ping": True,
        "pool_size": 5,
        "max_overflow": 2,
        "pool_recycle": 300,
    }
    host = parsed.host or ""
    query = dict(parsed.query or {})
    if host not in {"localhost", "127.0.0.1", "::1"} and "sslmode" not in query:
        kwargs["connect_args"] = {"sslmode": "require"}
    return kwargs


def build_engine(url: str | None = None):
    url = normalize_database_url(url or DATABASE_URL)
    return create_engine(url, **engine_kwargs(url))


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as session:
        yield session
