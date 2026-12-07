"""Health checks, matching logic and migrations."""

from pathlib import Path

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from alembic import command
from app.services.matching import calculate_match

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_liveness_and_readiness(client: TestClient):  # health needs no login
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ok"}


def test_request_id_is_echoed(client: TestClient):
    response = client.get("/health/live", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"


def test_calculate_match():
    assert calculate_match([], ["python"]) == 0
    assert calculate_match(["Python"], ["python"]) == 98
    assert calculate_match(["Go", "Rust"], ["python"]) == 45
    assert calculate_match(["Python", "Go"], ["python"]) == 72


def test_migrations_create_jobs_table(tmp_path: Path):
    """The Alembic migrations must build the same tables the models describe."""
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False

    command.upgrade(config, "head")
    columns = {col["name"] for col in inspect(create_engine(url)).get_columns("jobs")}
    assert {"id", "company", "skills", "status", "created_at", "updated_at"} <= columns

    command.downgrade(config, "base")
    assert "jobs" not in inspect(create_engine(url)).get_table_names()
