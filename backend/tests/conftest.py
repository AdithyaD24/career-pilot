"""Shared pytest fixtures.

Each test gets a fresh in-memory SQLite database. We swap the app's real
`get_db` dependency for one that uses it via `app.dependency_overrides`,
which is the standard FastAPI way to test.
"""

import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SEED_DEMO_DATA", "false")

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import DEFAULT_CANDIDATE_SKILLS
from app.db.base import Base
from app.db.session import enable_sqlite_foreign_keys, get_db
from app.main import app


@pytest.fixture
def db_session() -> Iterator[Session]:
    # StaticPool keeps one connection, so the in-memory database survives across sessions.
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client: TestClient, email: str = "dev@example.com") -> dict[str, str]:
    """Create an account and return the Authorization header for it."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Test Dev", "password": "correct-horse-battery"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def auth_client(client: TestClient) -> TestClient:
    """A client that is logged in: every request carries a valid Bearer token."""
    client.headers.update(register(client))
    # Match scores use the user's own skills; give the test user the default profile.
    response = client.patch("/api/v1/auth/me", json={"skills": DEFAULT_CANDIDATE_SKILLS})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def job_payload() -> dict:
    return {
        "company": "Acme",
        "role": "Python Engineer",
        "location": "Remote",
        "work_mode": "remote",
        "status": "applied",
        "min_ctc": 7,
        "max_ctc": 9,
        "skills": ["Python", "FastAPI", "PostgreSQL"],
        "source_url": "https://example.com/jobs/acme",
    }
