import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import register
from tests.test_auth import login

PASSWORD = "correct-horse-battery"  # what register() uses


def test_locks_email_after_too_many_failures(client: TestClient):
    register(client, "target@example.com")
    limit = get_settings().login_max_failures_per_email

    for _ in range(limit):
        assert login(client, "target@example.com", "wrong-password").status_code == 401

    # Even the right password is refused while locked, so guessing can't continue.
    blocked = login(client, "target@example.com", PASSWORD)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= get_settings().login_window_minutes * 60

    # Other accounts are unaffected (the IP limit is higher than the email limit).
    register(client, "other@example.com")
    assert login(client, "other@example.com", PASSWORD).status_code == 200


def test_successful_login_resets_the_counter(client: TestClient):
    register(client, "reset@example.com")
    limit = get_settings().login_max_failures_per_email

    for _ in range(limit - 1):
        login(client, "reset@example.com", "wrong-password")
    assert login(client, "reset@example.com", PASSWORD).status_code == 200

    for _ in range(limit - 1):
        assert login(client, "reset@example.com", "wrong-password").status_code == 401
    assert login(client, "reset@example.com", PASSWORD).status_code == 200


def test_email_matching_is_case_insensitive(client: TestClient):
    register(client, "case@example.com")
    for _ in range(get_settings().login_max_failures_per_email):
        login(client, "CASE@example.com", "wrong-password")
    assert login(client, "case@example.com", PASSWORD).status_code == 429


def test_locks_ip_trying_many_accounts(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "login_max_failures_per_ip", 3)
    for i in range(3):
        assert login(client, f"user{i}@example.com", "guess-password").status_code == 401
    assert login(client, "fresh@example.com", "guess-password").status_code == 429
