"""The message classifier: keyword rules, the Ollama model (mocked) and how they combine."""

import json

import pytest

from app.core import http
from app.core.config import get_settings
from app.models import JobStatus
from app.services.classifier import KnownJob, MessageInput, classify
from app.services.classifier.matching import extract_company, match_job
from app.services.classifier.rules import classify_with_rules

JOBS = [
    KnownJob(id=1, company="Acme Corp", role="Backend Engineer", status=JobStatus.applied),
    KnownJob(id=2, company="Globex", role="Data Analyst", status=JobStatus.interview),
]


@pytest.mark.parametrize(
    ("subject", "body", "expected"),
    [
        (
            "Thank you for applying to Acme",
            "We have received your application for Backend Engineer.",
            "applied",
        ),
        (
            "Your application",
            "Unfortunately, we have decided to move forward with other candidates.",
            "rejected",
        ),
        ("Interview invitation", "We'd like to schedule an interview with you next week.", "interview"),
        ("Next steps", "Please complete the online assessment on HackerRank within 3 days.", "assessment"),
        ("Offer letter", "We are pleased to offer you the position of Data Analyst.", "offer"),
        ("Withdrawal", "This confirms that you have withdrawn your application.", "withdrawn"),
    ],
)
def test_rules_detect_each_stage(subject: str, body: str, expected: str):
    result = classify_with_rules(MessageInput(body=body, subject=subject))
    assert result.is_job_related
    assert result.status == JobStatus(expected)


def test_rules_ignore_unrelated_mail():
    result = classify_with_rules(MessageInput(body="Your pizza is on the way!", subject="Order #123"))
    assert not result.is_job_related


def test_rejection_wins_over_words_from_earlier_stages():
    body = "Thank you for your application and for taking the time to interview. Unfortunately we will not be moving forward."
    assert classify_with_rules(MessageInput(body=body)).status == JobStatus.rejected


def test_company_comes_from_sender_and_matches_a_tracked_job():
    message = MessageInput(body="We'd like to schedule an interview.", sender="Acme Careers <jobs@acme.com>")
    assert match_job(extract_company(message), "", message, JOBS).id == 1


def test_company_is_not_taken_from_applicant_tracking_systems():
    message = MessageInput(body="Thanks for applying", sender="no-reply@greenhouse.io")
    assert extract_company(message) != "Greenhouse"


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch):
    """Pretend an Ollama server answers with `ollama.reply` (a dict) or raises `ollama.error`."""

    class Fake:
        reply: dict = {}
        error: Exception | None = None
        calls: list = []

    def fake_request(method, url, **kwargs):
        Fake.calls.append((url, kwargs["json_body"]))
        if Fake.error:
            raise Fake.error
        return {"message": {"content": json.dumps(Fake.reply)}}

    monkeypatch.setattr(get_settings(), "ollama_url", "http://ollama:11434")
    monkeypatch.setattr(http, "request_json", fake_request)
    Fake.calls = []
    return Fake


def test_model_and_rules_agree(ollama):
    ollama.reply = {
        "is_job_related": True,
        "status": "interview",
        "job_id": 1,
        "confidence": 0.8,
        "reason": "invite",
    }
    result = classify(MessageInput(body="We'd like to schedule an interview with you."), JOBS)
    assert result.status == JobStatus.interview
    assert result.job_id == 1
    assert result.confidence >= 0.9
    assert result.classifier.startswith("ollama:")
    url, body = ollama.calls[0]
    assert url == "http://ollama:11434/api/chat"
    assert body["format"]["type"] == "object"  # structured output schema
    assert body["options"]["temperature"] == 0


def test_disagreement_is_never_confident(ollama):
    ollama.reply = {"is_job_related": True, "status": "offer", "confidence": 0.95}
    result = classify(
        MessageInput(body="Unfortunately we will not be moving forward with your application."), JOBS
    )
    assert result.confidence <= 0.5


def test_model_understands_indirect_wording(ollama):
    ollama.reply = {"is_job_related": True, "status": "rejected", "job_id": 2, "confidence": 0.9}
    result = classify(MessageInput(body="We've decided the timing isn't right on our side."), JOBS)
    assert result.status == JobStatus.rejected
    assert 0.75 <= result.confidence <= 0.85  # model alone: capped but can still auto-apply


def test_invented_job_ids_are_dropped(ollama):
    ollama.reply = {"is_job_related": True, "status": "interview", "job_id": 999, "confidence": 0.9}
    assert classify(MessageInput(body="Let's schedule an interview."), JOBS).job_id != 999


@pytest.mark.parametrize("error", [OSError("connection refused"), http.HttpError(500, "boom")])
def test_falls_back_to_rules_when_model_is_down(ollama, error):
    ollama.error = error
    result = classify(MessageInput(body="We'd like to schedule an interview with you."), JOBS)
    assert result.status == JobStatus.interview
    assert result.classifier == "rules"


def test_invalid_model_output_falls_back_to_rules(ollama):
    ollama.reply = {"is_job_related": True, "status": "hired!!", "confidence": 3}
    assert classify(MessageInput(body="We'd like to schedule an interview."), JOBS).classifier == "rules"


def test_rules_only_when_ollama_is_not_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "ollama_url", None)
    monkeypatch.setattr(http, "request_json", lambda *a, **k: pytest.fail("must not call Ollama"))
    assert classify(MessageInput(body="We'd like to schedule an interview."), JOBS).classifier == "rules"
