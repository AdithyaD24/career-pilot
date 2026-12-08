"""Cookie sessions: httpOnly cookies, CSRF, refresh-token rotation, theft detection and sign-out."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from app.db.base import utcnow
from app.models import UserSession

AUTH = "/api/v1/auth"
JOBS = "/api/v1/jobs"
PASSWORD = "correct-horse-battery"


def sign_up(client: TestClient, email: str = "dev@example.com") -> dict:
    response = client.post(
        f"{AUTH}/register", json={"email": email, "full_name": "Dev", "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    return response.json()


def set_cookie_headers(response) -> list[str]:
    return response.headers.get_list("set-cookie")


def test_sign_in_sets_httponly_cookies(client: TestClient):
    response = client.post(
        f"{AUTH}/register", json={"email": "a@example.com", "full_name": "A", "password": PASSWORD}
    )
    cookies = set_cookie_headers(response)
    access = next(c for c in cookies if c.startswith(f"{ACCESS_COOKIE}="))
    refresh = next(c for c in cookies if c.startswith(f"{REFRESH_COOKIE}="))
    assert "HttpOnly" in access and "SameSite=lax" in access and "Path=/;" in access
    assert "HttpOnly" in refresh and "Path=/api/v1/auth" in refresh  # only sent to auth routes
    body = response.json()
    assert body["csrf_token"] and body["user"]["email"] == "a@example.com"


def test_cookie_requests_need_the_csrf_header_for_changes(client: TestClient):
    csrf = sign_up(client)["csrf_token"]
    assert client.get(f"{AUTH}/me").status_code == 200  # reading needs only the cookie

    job = {"company": "Acme", "role": "Engineer"}
    assert client.post(JOBS, json=job).status_code == 403
    assert client.post(JOBS, json=job, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.post(JOBS, json=job, headers={"X-CSRF-Token": csrf}).status_code == 201


def test_bearer_tokens_need_no_csrf(client: TestClient):
    token = sign_up(client)["access_token"]
    client.cookies.clear()
    response = client.post(
        JOBS, json={"company": "Acme", "role": "Engineer"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 201


def test_refresh_rotates_the_refresh_token(client: TestClient):
    sign_up(client)
    first = client.cookies.get(REFRESH_COOKIE)
    response = client.post(f"{AUTH}/refresh")
    assert response.status_code == 200, response.text
    second = client.cookies.get(REFRESH_COOKIE)
    assert second and second != first
    assert response.json()["csrf_token"]


def test_reusing_an_old_refresh_token_revokes_the_session(client: TestClient, db_session: Session):
    sign_up(client)
    stolen = client.cookies.get(REFRESH_COOKIE)
    real_user = client.post(f"{AUTH}/refresh").json()  # the real user refreshes: `stolen` is now old
    real_auth = {"Authorization": f"Bearer {real_user['access_token']}"}
    # Pretend the refresh happened a while ago (outside the two-tabs grace period).
    db_session.execute(update(UserSession).values(rotated_at=utcnow() - timedelta(minutes=5)))
    db_session.commit()

    client.cookies.clear()
    assert client.post(f"{AUTH}/refresh", headers={"Cookie": f"{REFRESH_COOKIE}={stolen}"}).status_code == 401
    # The whole session is gone, also for the real user.
    assert client.get(f"{AUTH}/me", headers=real_auth).status_code == 401


def test_two_tabs_refreshing_at_once_both_succeed(client: TestClient):
    sign_up(client)
    same_token = client.cookies.get(REFRESH_COOKIE)
    assert client.post(f"{AUTH}/refresh").status_code == 200
    client.cookies.clear()  # second tab, same moment, still holding the same token
    second = client.post(f"{AUTH}/refresh", headers={"Cookie": f"{REFRESH_COOKIE}={same_token}"})
    assert second.status_code == 200
    assert not any(c.startswith(f"{REFRESH_COOKIE}=") for c in set_cookie_headers(second))


def test_expired_session_cannot_refresh_and_cookies_are_cleared(client: TestClient, db_session: Session):
    sign_up(client)
    db_session.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db_session.commit()
    response = client.post(f"{AUTH}/refresh")
    assert response.status_code == 401
    assert any(c.startswith(f'{ACCESS_COOKIE}=""') for c in set_cookie_headers(response))


def test_refresh_without_cookie_is_401(client: TestClient):
    assert client.post(f"{AUTH}/refresh").status_code == 401


def test_logout_ends_the_session_immediately(client: TestClient):
    token = sign_up(client)["access_token"]
    assert client.post(f"{AUTH}/logout").status_code == 204
    # The access token hasn't expired, but its session has.
    client.cookies.clear()
    assert client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_sessions_list_and_sign_out_elsewhere(client: TestClient):
    sign_up(client)
    laptop = client.post(f"{AUTH}/login", data={"username": "dev@example.com", "password": PASSWORD}).json()
    phone = client.post(f"{AUTH}/login", data={"username": "dev@example.com", "password": PASSWORD}).json()
    me = {"Authorization": f"Bearer {phone['access_token']}"}

    listed = client.get(f"{AUTH}/sessions", headers=me).json()
    assert len(listed) == 3
    assert [s["current"] for s in listed].count(True) == 1

    other = next(s for s in listed if not s["current"])
    assert client.delete(f"{AUTH}/sessions/{other['id']}", headers=me).status_code == 204
    assert len(client.get(f"{AUTH}/sessions", headers=me).json()) == 2

    assert client.post(f"{AUTH}/logout-all", headers=me).status_code == 204
    laptop_auth = {"Authorization": f"Bearer {laptop['access_token']}"}
    assert client.get(f"{AUTH}/me", headers=laptop_auth).status_code == 401


def test_cannot_revoke_someone_elses_session(client: TestClient):
    alice = sign_up(client, "alice@example.com")
    bob = sign_up(client, "bob@example.com")
    alice_sessions = client.get(
        f"{AUTH}/sessions", headers={"Authorization": f"Bearer {alice['access_token']}"}
    ).json()
    response = client.delete(
        f"{AUTH}/sessions/{alice_sessions[0]['id']}",
        headers={"Authorization": f"Bearer {bob['access_token']}"},
    )
    assert response.status_code == 404
