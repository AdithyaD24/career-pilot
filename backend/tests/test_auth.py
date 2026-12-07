from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import register

AUTH = "/api/v1/auth"
JOBS = "/api/v1/jobs"


def login(client: TestClient, email: str, password: str):
    # OAuth2 password flow: form-encoded body, the email goes in the `username` field.
    return client.post(f"{AUTH}/login", data={"username": email, "password": password})


def test_register_login_and_me(client: TestClient):
    register(client, "Ada@Example.com")

    response = login(client, "ada@example.com", "correct-horse-battery")  # email is case-insensitive
    assert response.status_code == 200
    token = response.json()
    assert token["token_type"] == "bearer"
    assert token["expires_in"] == get_settings().access_token_expire_minutes * 60

    me = client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {token['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"
    assert "hashed_password" not in me.json()


def test_register_rejects_duplicate_email_and_weak_password(client: TestClient):
    register(client, "dup@example.com")
    duplicate = client.post(
        f"{AUTH}/register",
        json={"email": "DUP@example.com", "full_name": "Again", "password": "another-password"},
    )
    assert duplicate.status_code == 409

    weak = client.post(
        f"{AUTH}/register", json={"email": "w@example.com", "full_name": "W", "password": "short"}
    )
    assert weak.status_code == 422


def test_login_rejects_wrong_password_and_unknown_email(client: TestClient):
    register(client, "bob@example.com")
    for email, password in [("bob@example.com", "wrong-password"), ("nobody@example.com", "whatever-pass")]:
        response = login(client, email, password)
        assert response.status_code == 401
        assert response.json() == {"detail": "Incorrect email or password"}
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_protected_routes_require_a_valid_token(client: TestClient):
    assert client.get(JOBS).status_code == 401
    assert client.get("/api/v1/analytics").status_code == 401
    assert client.get(JOBS, headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401


def test_expired_and_forged_tokens_are_rejected(client: TestClient):
    register(client)
    settings = get_settings()
    past = datetime.now(UTC) - timedelta(hours=2)

    expired = jwt.encode(
        {"sub": "1", "iat": past, "exp": past + timedelta(minutes=1)},
        settings.secret_key.get_secret_value(),
        algorithm="HS256",
    )
    forged = jwt.encode(
        {"sub": "1", "exp": datetime.now(UTC) + timedelta(hours=1)}, "x" * 40, algorithm="HS256"
    )

    for token in (expired, forged):
        assert client.get(JOBS, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_users_only_see_their_own_jobs(client: TestClient, job_payload: dict):
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")

    job_id = client.post(JOBS, json=job_payload, headers=alice).json()["id"]

    assert client.get(JOBS, headers=bob).json()["total"] == 0
    assert client.get("/api/v1/analytics", headers=bob).json()["total"] == 0
    # Someone else's job looks exactly like a missing one.
    assert client.get(f"{JOBS}/{job_id}", headers=bob).status_code == 404
    assert client.patch(f"{JOBS}/{job_id}", json={"status": "offer"}, headers=bob).status_code == 404
    assert client.delete(f"{JOBS}/{job_id}", headers=bob).status_code == 404

    assert client.get(f"{JOBS}/{job_id}", headers=alice).json()["status"] == "applied"
