"""Alembic migration environment.

Create a migration after changing a model:
    alembic revision --autogenerate -m "add salary currency"
Apply migrations:
    alembic upgrade head

Supabase: every table in the public schema is reachable through Supabase's REST API.
Enable Row Level Security on each NEW table in its migration (see the
enable_row_level_security revision), or it may be readable with the public anon key.
"""

from logging.config import fileConfig

import app.models  # noqa: F401  (registers every model on Base.metadata)
from alembic import context
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import build_engine

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# A URL set programmatically (e.g. by tests) wins over the app setting. We deliberately don't
# copy DATABASE_URL into the ini config: its parser treats "%" specially, and URL-encoded
# passwords (common with Supabase) contain "%".
database_url = config.get_main_option("sqlalchemy.url") or get_settings().database_url

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Same SSL / pooler handling as the app (see app/db/session.py), but no pool for a one-off run.
    connectable = build_engine(database_url, null_pool=True)
    with connectable.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # SQLite changes a table by copying it and dropping the original. With foreign keys
            # on, dropping e.g. `users` would cascade-delete every job. Turn them off while
            # migrating (must happen outside a transaction), and check them at the end.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        # render_as_batch lets ALTER TABLE migrations work on SQLite too.
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
        if sqlite:
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"Migration left rows with broken foreign keys: {broken[:5]}")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
