"""Mail sync: Gmail and Outlook (with Google and Microsoft mocked) and IMAP (with a fake server)."""

import base64
import imaplib
import socket
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.core import http, netguard
from app.core.config import get_settings
from app.core.crypto import decrypt
from app.db.session import get_session_factory
from app.main import app
from app.models import MailConnection, MailProvider
from app.services.mail import gmail, imap

JOBS = "/api/v1/jobs"
MESSAGES = "/api/v1/inbox/messages"
INTEGRATIONS = "/api/v1/integrations"


@pytest.fixture(autouse=True)
def rules_only(monkeypatch: pytest.MonkeyPatch, db_session: Session) -> None:
    """Keyword rules only (the AI path is in test_classifier.py); background syncs use the test DB."""
    monkeypatch.setattr(get_settings(), "ollama_url", None)
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)
    app.dependency_overrides[get_session_factory] = lambda: factory


def add_job(client: TestClient, company: str = "Acme") -> dict:
    response = client.post(JOBS, json={"company": company, "role": "Backend Engineer", "status": "applied"})
    assert response.status_code == 201, response.text
    return response.json()


def status_of(client: TestClient, job_id: int) -> str:
    return client.get(f"{JOBS}/{job_id}").json()["status"]


def mailbox(client: TestClient, provider: str) -> dict:
    status = client.get(INTEGRATIONS).json()
    return next(item for item in status["mailboxes"] if item["provider"] == provider)


# --- Gmail -------------------------------------------------------------------------------------


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def gmail_message(message_id: str, sender: str, subject: str, body: str, at_ms: int) -> dict:
    return {
        "id": message_id,
        "internalDate": str(at_ms),
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}],
            "parts": [
                {"mimeType": "text/html", "body": {"data": b64(f"<p>{body}</p>")}},
                {"mimeType": "text/plain", "body": {"data": b64(body)}},
            ],
        },
    }


class FakeGoogle:
    def __init__(self) -> None:
        self.messages: dict[str, dict] = {}
        self.calls: list[str] = []
        self.refresh_fails = False

    def __call__(self, method: str, url: str, **kwargs) -> dict:
        self.calls.append(url)
        if url == gmail.TOKEN_URL and kwargs["form"]["grant_type"] == "authorization_code":
            return {"access_token": "at", "refresh_token": "rt-secret", "scope": gmail.SCOPE}
        if url == gmail.TOKEN_URL:
            if self.refresh_fails:
                raise http.HttpError(400, '{"error": "invalid_grant"}')
            return {"access_token": "at"}
        if url == gmail.REVOKE_URL:
            return {}
        if url.endswith("/profile"):
            return {"emailAddress": "me@gmail.example"}
        if url.endswith("/messages"):
            return {"messages": [{"id": i} for i in self.messages]}
        return self.messages[url.rsplit("/", 1)[1]]


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(get_settings(), "google_client_id", "client-id")
    monkeypatch.setattr(get_settings(), "google_client_secret", SecretStr("client-secret"))
    monkeypatch.setattr(http, "request_json", fake)
    return fake


def test_gmail_connect_and_sync(auth_client: TestClient, google: FakeGoogle, db_session: Session):
    job = add_job(auth_client)
    google.messages = {
        # Out of order on purpose: the sync processes oldest first.
        "m2": gmail_message(
            "m2", "Acme <jobs@acme.com>", "Offer", "We are pleased to offer you the role!", 2000
        ),
        "m1": gmail_message("m1", "Acme <jobs@acme.com>", "Interview", "Let's schedule an interview.", 1000),
        "m3": gmail_message("m3", "Shop <deals@shop.com>", "Sale", "50% off shoes, this week only", 3000),
    }

    connected = auth_client.post(f"{INTEGRATIONS}/gmail/connect", json={"code": "4/auth-code-from-google"})
    assert connected.status_code == 200, connected.text
    gmail_status = next(m for m in connected.json()["mailboxes"] if m["provider"] == "gmail")
    assert gmail_status["account_email"] == "me@gmail.example" and gmail_status["connected"]

    # The refresh token is stored encrypted, never in plain text.
    stored = db_session.query(MailConnection).one()
    assert stored.provider == MailProvider.gmail and "rt-secret" not in stored.encrypted_secret

    # The first sync ran in the background after the response.
    assert status_of(auth_client, job["id"]) == "offer"
    status = mailbox(auth_client, "gmail")
    assert status["messages_processed"] == 3 and status["last_error"] == "" and not status["syncing"]

    # Unrelated mail keeps nothing but its id.
    ignored = auth_client.get(MESSAGES, params={"outcome": "ignored"}).json()["items"]
    assert ignored[0]["subject"] == "" and ignored[0]["snippet"] == ""

    # Syncing again doesn't process the same emails twice.
    google.calls.clear()
    assert auth_client.post(f"{INTEGRATIONS}/gmail/sync").status_code == 202
    assert not any(url.endswith(("/m1", "/m2", "/m3")) for url in google.calls)
    assert mailbox(auth_client, "gmail")["messages_processed"] == 3


def test_gmail_revoked_access_asks_to_reconnect(auth_client: TestClient, google: FakeGoogle):
    auth_client.post(f"{INTEGRATIONS}/gmail/connect", json={"code": "4/auth-code-from-google"})
    google.refresh_fails = True
    auth_client.post(f"{INTEGRATIONS}/gmail/sync")
    assert "reconnect Gmail" in mailbox(auth_client, "gmail")["last_error"]


def test_gmail_disconnect_revokes_access(auth_client: TestClient, google: FakeGoogle):
    auth_client.post(f"{INTEGRATIONS}/gmail/connect", json={"code": "4/auth-code-from-google"})
    assert auth_client.delete(f"{INTEGRATIONS}/gmail").status_code == 204
    assert gmail.REVOKE_URL in google.calls
    assert mailbox(auth_client, "gmail")["connected"] is False


def test_providers_need_server_configuration(auth_client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "google_client_secret", None)
    monkeypatch.setattr(get_settings(), "microsoft_client_id", None)
    monkeypatch.setattr(get_settings(), "imap_enabled", False)
    status = auth_client.get(INTEGRATIONS).json()
    assert [m["available"] for m in status["mailboxes"]] == [False, False, False]
    assert auth_client.post(f"{INTEGRATIONS}/gmail/connect", json={"code": "4/auth-code"}).status_code == 503
    assert auth_client.get(f"{INTEGRATIONS}/outlook/authorize").status_code == 503
    imap_body = {"email": "me@yahoo.com", "password": "app-password"}
    assert auth_client.post(f"{INTEGRATIONS}/imap/connect", json=imap_body).status_code == 503


def test_sync_and_disconnect_need_a_connection(auth_client: TestClient):
    assert auth_client.post(f"{INTEGRATIONS}/outlook/sync").status_code == 400
    assert auth_client.delete(f"{INTEGRATIONS}/outlook").status_code == 204  # nothing to do is fine
    assert auth_client.post(f"{INTEGRATIONS}/fax/sync").status_code == 422


# --- Outlook -----------------------------------------------------------------------------------


def graph_message(message_id: str, subject: str, body: str, at: str, sender: str = "Acme") -> dict:
    return {
        "id": message_id,
        "subject": subject,
        "from": {"emailAddress": {"name": sender, "address": "jobs@acme.com"}},
        "receivedDateTime": at,
        "body": {"contentType": "text", "content": body},
    }


class FakeMicrosoft:
    def __init__(self) -> None:
        self.pages: list[list[dict]] = []
        self.token_forms: list[dict] = []
        self.refresh_fails = False
        self.graph_calls: list[tuple[str, dict | None]] = []
        self.refresh_count = 0

    def __call__(self, method: str, url: str, **kwargs) -> dict:
        if url.endswith("/oauth2/v2.0/token"):
            form = kwargs["form"]
            self.token_forms.append(form)
            if form["grant_type"] == "authorization_code":
                return {
                    "access_token": "at",
                    "refresh_token": "rt-1",
                    "scope": "https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/User.Read",
                }
            if self.refresh_fails:
                raise http.HttpError(400, '{"error": "invalid_grant"}')
            self.refresh_count += 1
            return {"access_token": "at", "refresh_token": f"rt-rotated-{self.refresh_count}"}
        self.graph_calls.append((url, kwargs.get("params")))
        if "page=" in url or url.endswith("/inbox/messages"):
            index = int(url.rsplit("page=", 1)[1]) if "page=" in url else 0
            page: dict = {"value": self.pages[index] if index < len(self.pages) else []}
            if index + 1 < len(self.pages):
                page["@odata.nextLink"] = f"https://graph.microsoft.com/v1.0/next?page={index + 1}"
            return page
        if url.endswith("/me"):
            return {"mail": None, "userPrincipalName": "me@outlook.example"}
        raise AssertionError(f"unexpected call {url}")


@pytest.fixture
def microsoft(monkeypatch: pytest.MonkeyPatch) -> FakeMicrosoft:
    fake = FakeMicrosoft()
    monkeypatch.setattr(get_settings(), "microsoft_client_id", "ms-client")
    monkeypatch.setattr(get_settings(), "microsoft_client_secret", SecretStr("ms-secret"))
    monkeypatch.setattr(http, "request_json", fake)
    return fake


def start_outlook(client: TestClient) -> tuple[str, str]:
    response = client.get(f"{INTEGRATIONS}/outlook/authorize")
    assert response.status_code == 200, response.text
    query = parse_qs(urlparse(response.json()["url"]).query)
    assert query["redirect_uri"] == ["http://localhost:3000/integrations/outlook/callback"]
    assert query["code_challenge_method"] == ["S256"] and "Mail.Read" in query["scope"][0]
    return query["state"][0], response.json()["code_verifier"]


def test_outlook_connect_and_sync(auth_client: TestClient, microsoft: FakeMicrosoft, db_session: Session):
    job = add_job(auth_client)
    microsoft.pages = [
        [
            graph_message("o3", "Your weekly digest", "Top stories this week", "2026-12-03T10:00:00Z"),
            graph_message("o2", "Offer", "We are pleased to offer you the role!", "2026-12-02T10:00:00Z"),
        ],
        [graph_message("o1", "Interview", "Let's schedule an interview.", "2026-12-01T10:00:00Z")],
    ]
    state, verifier = start_outlook(auth_client)
    body = {"code": "M.code-from-microsoft", "state": state, "code_verifier": verifier}
    connected = auth_client.post(f"{INTEGRATIONS}/outlook/connect", json=body)
    assert connected.status_code == 200, connected.text
    assert microsoft.token_forms[0]["code_verifier"] == verifier  # PKCE
    assert mailbox(auth_client, "outlook")["account_email"] == "me@outlook.example"

    # Both pages were read; job mail was processed oldest first, the digest was skipped locally.
    assert status_of(auth_client, job["id"]) == "offer"
    assert mailbox(auth_client, "outlook")["messages_processed"] == 2
    first_call = next(params for url, params in microsoft.graph_calls if url.endswith("/inbox/messages"))
    assert first_call and first_call["$filter"].startswith("receivedDateTime ge ")

    # Microsoft rotates refresh tokens: the newest one is kept (encrypted).
    stored = db_session.query(MailConnection).one()
    db_session.refresh(stored)
    assert decrypt(stored.encrypted_secret) == "rt-rotated-1"


def test_outlook_rejects_a_state_from_another_user(
    auth_client: TestClient, microsoft: FakeMicrosoft, client: TestClient
):
    state, verifier = start_outlook(auth_client)
    # Sign in as someone else (cookies replace the first user's session).
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "other@example.com", "full_name": "Other", "password": "correct-horse-battery"},
    )
    headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    client.cookies.clear()
    body = {"code": "M.code-from-microsoft", "state": state, "code_verifier": verifier}
    response = client.post(f"{INTEGRATIONS}/outlook/connect", json=body, headers=headers)
    assert response.status_code == 400
    assert microsoft.token_forms == []  # the code was never exchanged


def test_outlook_revoked_access_asks_to_reconnect(auth_client: TestClient, microsoft: FakeMicrosoft):
    state, verifier = start_outlook(auth_client)
    body = {"code": "M.code-from-microsoft", "state": state, "code_verifier": verifier}
    auth_client.post(f"{INTEGRATIONS}/outlook/connect", json=body)
    microsoft.refresh_fails = True
    auth_client.post(f"{INTEGRATIONS}/outlook/sync")
    assert "reconnect Outlook" in mailbox(auth_client, "outlook")["last_error"]


# --- IMAP --------------------------------------------------------------------------------------


def raw_email(
    subject: str, body: str, *, html: bool = False, date: str = "Tue, 01 Dec 2026 10:00:00 +0000"
) -> bytes:
    message = EmailMessage()
    message["From"] = "Acme Careers <jobs@acme.com>"
    message["Subject"] = subject
    message["Date"] = date
    if html:
        message.set_content(f"<html><body><p>{body}</p></body></html>", subtype="html")
    else:
        message.set_content(body)
    return message.as_bytes()


class FakeImapServer:
    """Stands in for a logged-in imaplib client; records what the sync asked for."""

    def __init__(self) -> None:
        self.messages: dict[int, bytes] = {}
        self.password = "app-password"
        self.commands: list[tuple] = []
        self.selected_readonly: list[bool] = []
        self.logged_out = 0

    def open(self, host: str, username: str, password: str) -> "FakeImapServer":
        self.commands.append(("LOGIN", host, username))
        if password != self.password:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return self

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        self.selected_readonly.append(readonly)
        return "OK", [str(len(self.messages)).encode()]

    def response(self, code: str) -> tuple[str, list[bytes]]:
        return code, [b"777"]

    def uid(self, command: str, *args: str | None) -> tuple[str, list]:
        self.commands.append((command, *args))
        if command == "SEARCH":
            return "OK", [b" ".join(str(uid).encode() for uid in sorted(self.messages))]
        uid, spec = args
        assert spec is not None and "BODY.PEEK[]" in spec  # never marks mail as read
        raw = self.messages[int(str(uid))]
        return "OK", [(f"1 (UID {uid} BODY[]<0> {{{len(raw)}}}".encode(), raw), b")"]

    def logout(self) -> None:
        self.logged_out += 1


@pytest.fixture
def imap_server(monkeypatch: pytest.MonkeyPatch) -> FakeImapServer:
    server = FakeImapServer()
    monkeypatch.setattr(imap, "_open", server.open)
    return server


def test_imap_connect_and_sync(auth_client: TestClient, imap_server: FakeImapServer, db_session: Session):
    job = add_job(auth_client)
    imap_server.messages = {
        7: raw_email("Interview", "Let's schedule an interview.", date="Tue, 01 Dec 2026 10:00:00 +0000"),
        9: raw_email(
            "Offer",
            "We are pleased to offer you the role!",
            html=True,
            date="Wed, 02 Dec 2026 10:00:00 +0000",
        ),
    }
    body = {"email": "me@yahoo.com", "password": "app-password"}
    connected = auth_client.post(f"{INTEGRATIONS}/imap/connect", json=body)
    assert connected.status_code == 200, connected.text

    # The server was found from the address, and the password is stored encrypted.
    assert ("LOGIN", "imap.mail.yahoo.com", "me@yahoo.com") in imap_server.commands
    stored = db_session.query(MailConnection).one()
    assert stored.settings == {"host": "imap.mail.yahoo.com", "port": 993, "username": "me@yahoo.com"}
    assert "app-password" not in stored.encrypted_secret
    status = mailbox(auth_client, "imap")
    assert status["host"] == "imap.mail.yahoo.com" and status["messages_processed"] == 2

    # Read-only, server-side search for hiring words, oldest processed first.
    assert all(imap_server.selected_readonly)
    search = next(command for command in imap_server.commands if command[0] == "SEARCH")
    assert "SINCE" in search and "interview" in search
    assert status_of(auth_client, job["id"]) == "offer"

    # A second sync fetches nothing again (ids are UIDVALIDITY:UID).
    imap_server.commands.clear()
    auth_client.post(f"{INTEGRATIONS}/imap/sync")
    assert not any(command[0] == "FETCH" for command in imap_server.commands)
    assert imap_server.logged_out >= 3


def test_imap_connect_errors(auth_client: TestClient, imap_server: FakeImapServer):
    def connect(**body: str) -> tuple[int, str]:
        response = auth_client.post(f"{INTEGRATIONS}/imap/connect", json={"password": "app-password", **body})
        return response.status_code, response.json().get("detail", "")

    status, detail = connect(email="me@outlook.com")
    assert status == 400 and "Connect Outlook" in detail
    status, detail = connect(email="me@unknown-provider.example")
    assert status == 400 and "IMAP server" in detail
    status, detail = connect(email="me@yahoo.com", password="my-normal-password")
    assert status == 400 and "app password" in detail
    # A custom server and username are used as given.
    status, _ = connect(email="me@company.example", host="mail.company.example", username="me")
    assert status == 200
    assert ("LOGIN", "mail.company.example", "me") in imap_server.commands


def test_imap_connect_is_rate_limited(auth_client: TestClient, imap_server: FakeImapServer):
    body = {"email": "me@yahoo.com", "password": "wrong"}
    for _ in range(10):
        assert auth_client.post(f"{INTEGRATIONS}/imap/connect", json=body).status_code == 400
    assert auth_client.post(f"{INTEGRATIONS}/imap/connect", json=body).status_code == 429


def test_imap_password_change_asks_to_reconnect(auth_client: TestClient, imap_server: FakeImapServer):
    auth_client.post(
        f"{INTEGRATIONS}/imap/connect", json={"email": "me@yahoo.com", "password": "app-password"}
    )
    imap_server.password = "revoked"
    auth_client.post(f"{INTEGRATIONS}/imap/sync")
    assert "reconnect Email (IMAP)" in mailbox(auth_client, "imap")["last_error"]


def test_imap_parses_html_and_odd_charsets():
    message = EmailMessage()
    message["From"] = "=?utf-8?q?R=C3=A9sum=C3=A9_Team?= <hr@acme.com>"
    message["Subject"] = "Interview"
    message.set_content("<p>Hello&nbsp;there<br>Let&#39;s talk</p>", subtype="html", charset="iso-8859-1")
    parsed, _ = imap.parse_message(message.as_bytes())
    assert parsed.sender == "Résumé Team <hr@acme.com>"
    assert "Hello\xa0there" in parsed.body and "Let's talk" in parsed.body


def test_delete_account_disconnects_every_mailbox(
    auth_client: TestClient, imap_server: FakeImapServer, google: FakeGoogle, db_session: Session
):
    auth_client.post(f"{INTEGRATIONS}/gmail/connect", json={"code": "4/auth-code-from-google"})
    auth_client.post(
        f"{INTEGRATIONS}/imap/connect", json={"email": "me@yahoo.com", "password": "app-password"}
    )
    assert db_session.query(MailConnection).count() == 2
    response = auth_client.request(
        "DELETE", "/api/v1/auth/me", json={"confirm": "DELETE", "password": "correct-horse-battery"}
    )
    assert response.status_code == 204
    assert gmail.REVOKE_URL in google.calls
    assert db_session.query(MailConnection).count() == 0


# --- Network guard -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.1",
        "169.254.169.254",
        "::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",  # noqa: S104 (a blocked target, not a bind address)
        "localhost",
    ],
)
def test_netguard_blocks_private_addresses(host: str):
    with pytest.raises(netguard.BlockedAddressError):
        netguard.resolve_public(host, 993)


def test_netguard_checks_what_a_name_resolves_to(monkeypatch: pytest.MonkeyPatch):
    def resolve(answer: str):
        return lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (answer, 993))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve("10.1.2.3"))
    with pytest.raises(netguard.BlockedAddressError):
        netguard.resolve_public("imap.evil.example", 993)
    monkeypatch.setattr(socket, "getaddrinfo", resolve("93.184.216.34"))
    assert netguard.resolve_public("imap.good.example", 993) == "93.184.216.34"
