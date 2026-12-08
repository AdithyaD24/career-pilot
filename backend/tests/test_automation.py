"""The automatic pipeline: pasted messages, suggestions, undo and history. Mail sync: test_mail.py."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import register

JOBS = "/api/v1/jobs"
MESSAGES = "/api/v1/inbox/messages"


@pytest.fixture(autouse=True)
def rules_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests use the keyword rules; the AI path is covered in test_classifier.py."""
    monkeypatch.setattr(get_settings(), "ollama_url", None)


def add_job(client: TestClient, company: str = "Acme", status: str = "applied") -> dict:
    response = client.post(JOBS, json={"company": company, "role": "Backend Engineer", "status": status})
    assert response.status_code == 201, response.text
    return response.json()


def paste(
    client: TestClient, body: str, sender: str = "Acme Careers <jobs@acme.com>", subject: str = ""
) -> dict:
    response = client.post(MESSAGES, json={"body": body, "sender": sender, "subject": subject})
    assert response.status_code == 201, response.text
    return response.json()


def status_of(client: TestClient, job_id: int) -> str:
    return client.get(f"{JOBS}/{job_id}").json()["status"]


def test_clear_email_moves_the_job_forward_and_can_be_undone(auth_client: TestClient):
    job = add_job(auth_client)
    msg = paste(auth_client, "Hi! We'd like to schedule an interview with you for the Backend Engineer role.")

    assert msg["outcome"] == "applied"
    assert msg["detected_status"] == "interview"
    assert msg["job_id"] == job["id"]
    assert status_of(auth_client, job["id"]) == "interview"

    undo = auth_client.post(f"/api/v1/events/{msg['event_id']}/undo")
    assert undo.status_code == 200, undo.text
    assert undo.json()["job"]["status"] == "applied"
    assert auth_client.post(f"/api/v1/events/{msg['event_id']}/undo").status_code == 400  # only once


def test_rejection_closes_the_job_and_nothing_reopens_it(auth_client: TestClient):
    job = add_job(auth_client, status="interview")
    assert (
        paste(auth_client, "Unfortunately, we have decided to move forward with other candidates.")["outcome"]
        == "applied"
    )
    assert status_of(auth_client, job["id"]) == "rejected"

    late = paste(auth_client, "We'd like to schedule an interview with you.")
    assert late["outcome"] == "no_change"
    assert status_of(auth_client, job["id"]) == "rejected"


def test_older_news_never_moves_a_job_backwards(auth_client: TestClient):
    job = add_job(auth_client, status="interview")
    assert (
        paste(auth_client, "Thank you for applying! We have received your application.")["outcome"]
        == "no_change"
    )
    assert status_of(auth_client, job["id"]) == "interview"


def test_application_confirmation_creates_a_job(auth_client: TestClient):
    msg = paste(
        auth_client,
        "Thank you for applying to Initech for the Data Engineer position. We have received your application.",
        sender="Initech Talent <careers@initech.com>",
        subject="Thank you for applying to Initech",
    )
    assert msg["outcome"] == "created"
    job = auth_client.get(f"{JOBS}/{msg['job_id']}").json()
    assert job["company"] == "Initech"
    assert job["status"] == "applied"

    # Undo of an auto-created job removes it.
    assert auth_client.post(f"/api/v1/events/{msg['event_id']}/undo").json() == {"job": None}
    assert auth_client.get(f"{JOBS}/{msg['job_id']}").status_code == 404


def test_uncertain_message_becomes_a_suggestion_to_confirm(auth_client: TestClient):
    job = add_job(auth_client)
    msg = paste(auth_client, "Thanks for your patience, our recruiter will reach out soon.")
    assert msg["outcome"] == "suggested"
    assert status_of(auth_client, job["id"]) == "applied"

    pending = auth_client.get(MESSAGES, params={"outcome": "suggested"}).json()
    assert [m["id"] for m in pending["items"]] == [msg["id"]]

    confirmed = auth_client.post(f"{MESSAGES}/{msg['id']}/confirm", json={"job_id": job["id"]})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["outcome"] == "confirmed"
    assert status_of(auth_client, job["id"]) == "in_review"


def test_suggestion_can_be_corrected_or_dismissed(auth_client: TestClient):
    job = add_job(auth_client)
    first = paste(auth_client, "Our recruiter will reach out soon.")
    auth_client.post(f"{MESSAGES}/{first['id']}/confirm", json={"job_id": job["id"], "status": "assessment"})
    assert status_of(auth_client, job["id"]) == "assessment"

    second = paste(auth_client, "Sharing the compensation details soon.")  # weak hint of an offer
    assert second["outcome"] == "suggested"
    assert auth_client.post(f"{MESSAGES}/{second['id']}/dismiss").json()["outcome"] == "dismissed"
    assert auth_client.post(f"{MESSAGES}/{second['id']}/dismiss").status_code == 400


def test_unrelated_message_is_ignored(auth_client: TestClient):
    add_job(auth_client)
    assert (
        paste(auth_client, "Your pizza order is on the way!", sender="Pizza <hi@pizza.com>")["outcome"]
        == "ignored"
    )


def test_history_records_manual_and_automatic_changes(auth_client: TestClient):
    job = add_job(auth_client, status="saved")
    auth_client.patch(f"{JOBS}/{job['id']}", json={"status": "applied"})
    paste(auth_client, "We'd like to schedule an interview with you.", subject="Interview")

    events = auth_client.get(f"{JOBS}/{job['id']}/events").json()
    assert [(e["from_status"], e["to_status"], e["source"]) for e in events] == [
        ("applied", "interview", "message"),
        ("saved", "applied", "manual"),
        (None, "saved", "manual"),
    ]
    assert events[0]["can_undo"] and events[0]["message_subject"] == "Interview"
    assert not events[1]["can_undo"]  # only the latest change


def test_users_cannot_touch_each_others_messages_or_events(client: TestClient):
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")
    client.post(JOBS, json={"company": "Acme", "role": "Engineer", "status": "applied"}, headers=alice)
    msg = client.post(
        MESSAGES,
        json={"body": "We'd like to schedule an interview.", "sender": "jobs@acme.com"},
        headers=alice,
    ).json()
    assert msg["outcome"] == "applied"

    assert client.post(f"/api/v1/events/{msg['event_id']}/undo", headers=bob).status_code == 404
    assert client.post(f"{MESSAGES}/{msg['id']}/dismiss", headers=bob).status_code == 404
    assert client.get(MESSAGES, headers=bob).json()["total"] == 0


def test_requires_login(client: TestClient):
    assert client.post(MESSAGES, json={"body": "hello there friend"}).status_code == 401
    assert client.get("/api/v1/integrations").status_code == 401
