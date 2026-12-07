"""Database engine and per-request sessions.

Works with SQLite (local), any PostgreSQL, and Supabase. Supabase offers
three connection strings (Dashboard → Connect):

- Direct        db.<ref>.supabase.co:5432           IPv6 only unless you buy the IPv4 add-on
- Session pooler <region>.pooler.supabase.com:5432   IPv4; behaves like a direct connection
- Transaction pooler <region>.pooler.supabase.com:6543  IPv4; a connection is shared between
  clients per transaction, so server-side prepared statements must be disabled

Use the session pooler (or direct) for this long-running API and for
migrations. The transaction pooler also works; we detect port 6543 and
disable prepared statements automatically.
"""

from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

SUPABASE_TRANSACTION_POOLER_PORT = 6543


def is_supabase(url: str) -> bool:
    host = make_url(url).host or ""
    return host.endswith((".supabase.co", ".supabase.com"))


def engine_options(url: str) -> dict[str, Any]:
    """Driver and pool options for a database URL. Pure function, so it is easy to test."""
    parsed = make_url(url)
    settings = get_settings()

    if parsed.get_backend_name() == "sqlite":
        # FastAPI runs sync routes in a thread pool, so a connection may cross threads.
        return {"connect_args": {"check_same_thread": False}}

    connect_args: dict[str, Any] = {"connect_timeout": 10, "application_name": "career-pilot-api"}
    if is_supabase(url) and "sslmode" not in parsed.query:
        connect_args["sslmode"] = "require"  # Supabase rejects unencrypted connections
    if parsed.port == SUPABASE_TRANSACTION_POOLER_PORT:
        # psycopg prepares statements after a few executions; a transaction pooler may
        # route the next query to a different server connection where they don't exist.
        connect_args["prepare_threshold"] = None

    return {
        "connect_args": connect_args,
        "pool_pre_ping": True,  # test each connection before use; drop dead ones
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_recycle": settings.db_pool_recycle_seconds,
    }


def build_engine(url: str, *, null_pool: bool = False) -> Engine:
    """Create an engine. null_pool=True opens a fresh connection per use (for one-off scripts)."""
    options = engine_options(url)
    if null_pool:
        options = {"connect_args": options["connect_args"], "poolclass": NullPool}
    engine = create_engine(url, **options)
    enable_sqlite_foreign_keys(engine)
    return engine


def enable_sqlite_foreign_keys(target: Engine) -> None:
    """SQLite ignores foreign keys (and ON DELETE CASCADE) unless enabled on each connection."""
    if target.dialect.name != "sqlite":
        return

    @event.listens_for(target, "connect")
    def _on_connect(dbapi_connection, _record) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys=ON")


engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: open one session per request and always close it.

    Code before `yield` runs before the route; code after runs once the
    response is sent, even if the route raised an exception.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory() -> sessionmaker[Session]:
    """For background tasks, which outlive the request and need their own session. Tests override it."""
    return SessionLocal
