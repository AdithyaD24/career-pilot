"""Account settings, email verification, paste limits and follow-up reminders."""

from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.routes import auth as auth_routes
from app.core.config import get_settings
from app.models import Job, JobStatus, User
from app.services import reminders
from tests.conftest import register

AUTH = "/api/v1/auth"
JOBS = "/api/v1/jobs"
PASSWORD = "correct-horse-battery"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    sent: list[dict] = []
    monkeypatch.setattr(auth_routes, "send_email", lambda **email: sent.append(email))
    monkeypatch.setattr(reminders, "send_email", lambda **email: sent.append(email))
    return sent


def bearer(client: TestClient, email: str = "dev@example.com") -> dict[str, str]:
    headers = register(client, email)
    client.cookies.clear()  # use the Bearer token only
    return headers


def test_profile_update_and_per_user_match_scores(client: TestClient):
    me = bearer(client)
    job = client.post(
        JOBS, json={"company": "Acme", "role": "Dev", "skills": ["Python", "Go"]}, headers=me
    ).json()
    assert job["match_score"] is None  # no skills on the profile yet

    response = client.patch(f"{AUTH}/me", json={"skills": [" Python ", "python", "React"]}, headers=me)
    assert response.json()["skills"] == ["Python", "React"]
    assert client.get(f"{JOBS}/{job['id']}", headers=me).json()["match_score"] == 72  # 45 base + half of 53

    response = client.patch(
        f"{AUTH}/me", json={"full_name": "New Name", "email_reminders": False}, headers=me
    )
    assert response.json()["full_name"] == "New Name" and response.json()["email_reminders"] is False


def test_change_password_signs_out_other_sessions(client: TestClient):
    me = bearer(client)
    other = client.post(f"{AUTH}/login", data={"username": "dev@example.com", "password": PASSWORD}).json()
    client.cookies.clear()

    wrong = client.post(
        f"{AUTH}/change-password",
        json={"current_password": "nope", "new_password": "a-new-pass-1"},
        headers=me,
    )
    assert wrong.status_code == 400
    ok = client.post(
        f"{AUTH}/change-password",
        json={"current_password": PASSWORD, "new_password": "a-new-pass-1"},
        headers=me,
    )
    assert ok.status_code == 200, ok.text

    assert client.get(f"{AUTH}/me", headers=me).status_code == 200  # this device stays signed in
    assert (
        client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {other['access_token']}"}).status_code
        == 401
    )
    assert (
        client.post(
            f"{AUTH}/login", data={"username": "dev@example.com", "password": "a-new-pass-1"}
        ).status_code
        == 200
    )


def test_google_only_account_can_set_a_password(client: TestClient, db_session: Session):
    me = bearer(client)
    user = db_session.query(User).one()
    user.hashed_password = None  # as if created with Google
    db_session.commit()
    response = client.post(f"{AUTH}/change-password", json={"new_password": "first-password-1"}, headers=me)
    assert response.status_code == 200 and response.json()["has_password"] is True


def test_delete_account_removes_everything(client: TestClient, db_session: Session):
    me = bearer(client)
    client.post(JOBS, json={"company": "Acme", "role": "Dev"}, headers=me)

    assert (
        client.request(
            "DELETE", f"{AUTH}/me", json={"confirm": "DELETE", "password": "wrong"}, headers=me
        ).status_code
        == 400
    )
    assert (
        client.request(
            "DELETE", f"{AUTH}/me", json={"confirm": "yes", "password": PASSWORD}, headers=me
        ).status_code
        == 422
    )
    assert (
        client.request(
            "DELETE", f"{AUTH}/me", json={"confirm": "DELETE", "password": PASSWORD}, headers=me
        ).status_code
        == 204
    )

    assert client.get(f"{AUTH}/me", headers=me).status_code == 401
    assert db_session.query(User).count() == 0
    assert db_session.query(Job).count() == 0


def verification_token(email: dict) -> str:
    link = next(line for line in email["body"].splitlines() if "/verify-email?" in line)
    return parse_qs(urlparse(link).query)["token"][0]


def test_email_verification_flow(client: TestClient, outbox: list[dict]):
    me = bearer(client)
    assert client.get(f"{AUTH}/me", headers=me).json()["email_verified"] is False
    assert outbox[0]["subject"] == "Confirm your CareerPilot email"

    assert client.post(f"{AUTH}/verify-email", json={"token": "x" * 40}).status_code == 400
    assert (
        client.post(f"{AUTH}/verify-email", json={"token": verification_token(outbox[0])}).status_code == 200
    )
    assert client.get(f"{AUTH}/me", headers=me).json()["email_verified"] is True
    assert client.post(f"{AUTH}/verify-email/resend", headers=me).status_code == 400


def test_resend_verification(client: TestClient, outbox: list[dict]):
    me = bearer(client)
    assert client.post(f"{AUTH}/verify-email/resend", headers=me).status_code == 202
    assert len(outbox) == 2


def test_paste_is_rate_limited(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "paste_max_per_hour", 2)
    monkeypatch.setattr(get_settings(), "ollama_url", None)
    me = bearer(client)
    for _ in range(2):
        assert (
            client.post(
                "/api/v1/inbox/messages", json={"body": "hello there, a message"}, headers=me
            ).status_code
            == 201
        )
    limited = client.post("/api/v1/inbox/messages", json={"body": "hello there, a message"}, headers=me)
    assert limited.status_code == 429 and "Retry-After" in limited.headers


def test_follow_up_reminders(db_session: Session, outbox: list[dict]):
    today = date(2026, 12, 8)
    verified = User(email="v@example.com", full_name="Val", email_verified=True)
    unverified = User(email="u@example.com", full_name="Uma", email_verified=False)
    db_session.add_all([verified, unverified])
    db_session.flush()
    db_session.add_all(
        [
            Job(
                user_id=verified.id,
                company="Due",
                role="Dev",
                status=JobStatus.applied,
                follow_up_on=today,
                skills=[],
            ),
            Job(
                user_id=verified.id,
                company="Late",
                role="Dev",
                status=JobStatus.interview,
                follow_up_on=today - timedelta(days=2),
                skills=[],
            ),
            Job(
                user_id=verified.id,
                company="Later",
                role="Dev",
                status=JobStatus.applied,
                follow_up_on=today + timedelta(days=1),
                skills=[],
            ),
            Job(
                user_id=verified.id,
                company="Closed",
                role="Dev",
                status=JobStatus.rejected,
                follow_up_on=today,
                skills=[],
            ),
            Job(
                user_id=unverified.id,
                company="Nope",
                role="Dev",
                status=JobStatus.applied,
                follow_up_on=today,
                skills=[],
            ),
        ]
    )
    db_session.commit()
    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)

    assert reminders.send_due_reminders(factory, today) == 1
    assert outbox[0]["to"] == "v@example.com"
    assert "Due" in outbox[0]["body"] and "Late at" not in outbox[0]["body"]
    assert "Dev at Late (2 days overdue)" in outbox[0]["body"]
    assert "Later" not in outbox[0]["body"] and "Closed" not in outbox[0]["body"]

    assert reminders.send_due_reminders(factory, today) == 0  # each date is reminded once

    job = db_session.query(Job).filter_by(company="Due").one()
    job.follow_up_on = today + timedelta(days=3)  # rescheduled: remind again then
    db_session.commit()
    assert reminders.send_due_reminders(factory, today + timedelta(days=3)) == 1
