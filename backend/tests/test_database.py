"""Database connection settings, and migrations against a real PostgreSQL.

The PostgreSQL tests run only when TEST_POSTGRES_URL is set (CI sets it), e.g.
TEST_POSTGRES_URL=postgresql+psycopg://user:pass@localhost:5432/test pytest
"""

import os
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text

from alembic import command
from app.core.config import Settings
from app.db.base import Base
from app.db.session import engine_options

SUPABASE_SESSION = "postgresql+psycopg://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
SUPABASE_TRANSACTION = SUPABASE_SESSION.replace(":5432/", ":6543/")


@pytest.mark.parametrize("scheme", ["postgres://", "postgresql://"])
def test_plain_postgres_urls_use_psycopg3(scheme: str):
    settings = Settings(database_url=f"{scheme}u:p@db.example.com:5432/app")
    assert settings.database_url == "postgresql+psycopg://u:p@db.example.com:5432/app"


def test_supabase_requires_ssl():
    assert engine_options(SUPABASE_SESSION)["connect_args"]["sslmode"] == "require"
    assert "prepare_threshold" not in engine_options(SUPABASE_SESSION)["connect_args"]


def test_explicit_sslmode_in_url_is_respected():
    options = engine_options(SUPABASE_SESSION + "?sslmode=verify-full")
    assert "sslmode" not in options["connect_args"]  # left to the URL


def test_transaction_pooler_disables_prepared_statements():
    assert engine_options(SUPABASE_TRANSACTION)["connect_args"]["prepare_threshold"] is None


def test_plain_postgres_has_no_supabase_tweaks():
    args = engine_options("postgresql+psycopg://u:p@localhost:5432/app")["connect_args"]
    assert "sslmode" not in args
    assert "prepare_threshold" not in args


POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")
needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="set TEST_POSTGRES_URL to run")
BACKEND_DIR = Path(__file__).resolve().parents[1]


@needs_postgres
def test_postgres_migrations_enable_row_level_security_on_every_table():
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", POSTGRES_URL.replace("%", "%%"))  # configparser escaping
    config.attributes["configure_logger"] = False
    engine = create_engine(POSTGRES_URL)

    command.downgrade(config, "base")
    command.upgrade(config, "head")
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(:names)"),
                {"names": [*Base.metadata.tables, "alembic_version"]},
            ).all()
        rls = dict(rows)
        missing = sorted(name for name in [*Base.metadata.tables, "alembic_version"] if not rls.get(name))
        assert not missing, f"Enable row level security in a migration for: {missing}"

        # Downgrading all the way must also work on PostgreSQL (e.g. enum types are dropped).
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    finally:
        command.downgrade(config, "base")
        engine.dispose()
