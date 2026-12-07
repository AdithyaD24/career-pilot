from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.api.v1.routes import auth as auth_routes
from app.core.config import get_settings
from app.models import PasswordResetToken
from tests.conftest import register
from tests.test_auth import login

FORGOT = "/api/v1/auth/forgot-password"
RESET = "/api/v1/auth/reset-password"
NEW_PASSWORD = "brand-new-password-42"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture emails instead of sending them."""
    sent: list[dict] = []
    monkeypatch.setattr(auth_routes, "send_email", lambda **email: sent.append(email))
    return sent


def token_from(email: dict) -> str:
    link = next(line for line in email["body"].splitlines() if "/reset-password?" in line)
    assert link.startswith(get_settings().frontend_url)
    return parse_qs(urlparse(link).query)["token"][0]


def test_full_reset_flow(client: TestClient, outbox: list[dict]):
    register(client, "sam@example.com")

    response = client.post(FORGOT, json={"email": "SAM@example.com"})
    assert response.status_code == 202
    assert len(outbox) == 1
    assert outbox[0]["to"] == "sam@example.com"

    token = token_from(outbox[0])
    assert client.post(RESET, json={"token": token, "password": NEW_PASSWORD}).status_code == 200

    assert login(client, "sam@example.com", "correct-horse-battery").status_code == 401
    assert login(client, "sam@example.com", NEW_PASSWORD).status_code == 200

    # Single use.
    reused = client.post(RESET, json={"token": token, "password": "another-password-1"})
    assert reused.status_code == 400


def test_unknown_email_gets_the_same_answer_and_no_email(client: TestClient, outbox: list[dict]):
    register(client, "real@example.com")
    known = client.post(FORGOT, json={"email": "real@example.com"})
    unknown = client.post(FORGOT, json={"email": "ghost@example.com"})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()
    assert [email["to"] for email in outbox] == ["real@example.com"]


def test_cooldown_limits_reset_emails(client: TestClient, outbox: list[dict]):
    register(client, "spam@example.com")
    for _ in range(3):
        assert client.post(FORGOT, json={"email": "spam@example.com"}).status_code == 202
    assert len(outbox) == 1


def test_expired_and_bogus_tokens_are_rejected(client: TestClient, outbox: list[dict], db_session: Session):
    register(client, "late@example.com")
    client.post(FORGOT, json={"email": "late@example.com"})
    token = token_from(outbox[0])

    db_session.execute(update(PasswordResetToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db_session.commit()

    assert client.post(RESET, json={"token": token, "password": NEW_PASSWORD}).status_code == 400
    assert client.post(RESET, json={"token": "x" * 43, "password": NEW_PASSWORD}).status_code == 400


def test_reset_signs_out_existing_sessions(client: TestClient, outbox: list[dict]):
    register(client, "old@example.com")
    old_session = jwt.encode(
        {
            "sub": "1",
            "iat": datetime.now(UTC) - timedelta(minutes=5),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        get_settings().secret_key.get_secret_value(),
        algorithm="HS256",
    )
    headers = {"Authorization": f"Bearer {old_session}"}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    client.post(FORGOT, json={"email": "old@example.com"})
    client.post(RESET, json={"token": token_from(outbox[0]), "password": NEW_PASSWORD})

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_reset_validates_new_password(client: TestClient):
    assert client.post(RESET, json={"token": "x" * 43, "password": "short"}).status_code == 422


def test_reset_clears_login_lockout(client: TestClient, outbox: list[dict]):
    register(client, "locked@example.com")
    for _ in range(get_settings().login_max_failures_per_email):
        login(client, "locked@example.com", "wrong-password")
    assert login(client, "locked@example.com", "correct-horse-battery").status_code == 429

    client.post(FORGOT, json={"email": "locked@example.com"})
    client.post(RESET, json={"token": token_from(outbox[0]), "password": NEW_PASSWORD})
    assert login(client, "locked@example.com", NEW_PASSWORD).status_code == 200
