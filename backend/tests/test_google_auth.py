"""Google sign-in, with a locally generated RSA key standing in for Google's."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core import google
from app.core.config import get_settings
from tests.conftest import register
from tests.test_auth import login

CLIENT_ID = "test-client.apps.googleusercontent.com"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def fake_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "google_client_id", CLIENT_ID)
    monkeypatch.setattr(google, "_signing_key", lambda _token: PRIVATE_KEY.public_key())


def id_token(**overrides) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "google-123",
        "email": "ada@gmail.com",
        "email_verified": True,
        "name": "Ada Lovelace",
        "iat": now,
        "exp": now + timedelta(hours=1),
        **overrides,
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256")


def google_login(client: TestClient, token: str):
    return client.post("/api/v1/auth/google", json={"credential": token})


def me(client: TestClient, access_token: str):
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})


def test_first_google_login_creates_account(client: TestClient):
    response = google_login(client, id_token())
    assert response.status_code == 200
    profile = me(client, response.json()["access_token"]).json()
    assert profile["email"] == "ada@gmail.com"
    assert profile["full_name"] == "Ada Lovelace"
    assert profile["has_password"] is False
    assert profile["google_linked"] is True

    # Second time: same account, not a new one.
    again = google_login(client, id_token())
    assert me(client, again.json()["access_token"]).json()["id"] == profile["id"]
    # A Google-only account has no password to log in with.
    assert login(client, "ada@gmail.com", "anything-at-all").status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "someone-elses-app"},
        {"iss": "https://evil.example.com"},
        {"exp": datetime.now(UTC) - timedelta(minutes=5)},
        {"email_verified": False},
    ],
    ids=["wrong-audience", "wrong-issuer", "expired", "unverified-email"],
)
def test_rejects_untrustworthy_tokens(client: TestClient, overrides: dict):
    assert google_login(client, id_token(**overrides)).status_code == 401


def test_rejects_token_signed_by_another_key(client: TestClient):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode(
        {
            "iss": "accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "x",
            "email": "x@gmail.com",
            "email_verified": True,
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        other_key,
        algorithm="RS256",
    )
    assert google_login(client, forged).status_code == 401


def test_disabled_when_not_configured(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "google_client_id", None)
    assert google_login(client, id_token()).status_code == 503


def test_links_to_unverified_password_account_and_evicts_squatter(client: TestClient):
    """Pre-account takeover: an attacker registered the victim's email with a password first."""
    attacker = register(client, "ada@gmail.com")
    # Simulate a session the attacker opened a minute ago.
    old_token = jwt.encode(
        {
            "sub": "1",
            "iat": datetime.now(UTC) - timedelta(minutes=1),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        get_settings().secret_key.get_secret_value(),
        algorithm="HS256",
    )
    assert client.get("/api/v1/jobs", headers=attacker).status_code == 200

    victim = google_login(client, id_token())
    assert victim.status_code == 200
    profile = me(client, victim.json()["access_token"]).json()
    assert profile["id"] == 1
    assert profile["has_password"] is False

    # The attacker's password and older sessions no longer work.
    assert login(client, "ada@gmail.com", "correct-horse-battery").status_code == 401
    assert me(client, old_token).status_code == 401


def test_email_linked_to_a_different_google_account_conflicts(client: TestClient):
    assert google_login(client, id_token(sub="google-1")).status_code == 200
    assert google_login(client, id_token(sub="google-2")).status_code == 409
