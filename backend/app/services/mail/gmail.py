"""Gmail, read-only, through the Gmail API.

Flow:
1. The frontend asks Google for an *authorization code* with the
   `gmail.readonly` scope (Google's popup; the user sees exactly what is shared).
2. POST /integrations/gmail/connect sends the code here; we exchange it for a
   refresh token (with our client secret) and store it encrypted.
3. A sync gets a short-lived access token, searches recent job-related emails
   and returns them (see services/mail/__init__.py for the rest).
"""

import base64
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parseaddr

from sqlalchemy.orm import Session

from app.core import http
from app.core.config import get_settings
from app.core.crypto import decrypt
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.models import MailConnection, MailProvider
from app.services.classifier import MessageInput
from app.services.mail.base import (
    SEARCH_WORDS,
    FetchedMessage,
    MailAuthError,
    MailUnavailableError,
    html_to_text,
    tidy,
)
from app.services.mail.store import save_connection

logger = logging.getLogger(__name__)

LABEL = "Gmail"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a password)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"

# Gmail search: skip promotions/social and only fetch mail that looks hiring-related.
SEARCH_TERMS = " OR ".join(SEARCH_WORDS)


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.google_client_id and settings.google_client_secret)


def _client() -> dict[str, str]:
    settings = get_settings()
    secret = settings.google_client_secret
    return {
        "client_id": settings.google_client_id or "",
        "client_secret": secret.get_secret_value() if secret else "",
    }


def connect(db: Session, user_id: int, code: str) -> MailConnection:
    if not is_configured():
        raise ServiceUnavailableError("Gmail sync is not configured on this server")
    try:
        tokens = http.request_json(
            "POST",
            TOKEN_URL,
            # "postmessage" is the redirect URI for codes from Google's JS popup flow.
            form={
                **_client(),
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": "postmessage",
            },
        )
    except http.HttpError as exc:
        logger.info("Gmail code exchange failed: %s", exc)
        raise BadRequestError("Google sign-in failed or expired. Please try again.") from None
    except OSError:
        raise ServiceUnavailableError("Could not reach Google. Please try again.") from None

    if SCOPE not in str(tokens.get("scope", "")).split():
        raise BadRequestError("Please allow CareerPilot to read your Gmail to enable sync")
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise BadRequestError("Google did not grant offline access. Please try connecting again.")
    try:
        profile = _gmail_get("/profile", tokens["access_token"])
    except (http.HttpError, OSError):
        raise ServiceUnavailableError("Could not reach Gmail. Please try again.") from None
    return save_connection(
        db,
        user_id,
        MailProvider.gmail,
        account_email=str(profile.get("emailAddress", "")),
        secret=refresh_token,
    )


def revoke(connection: MailConnection) -> None:
    token = decrypt(connection.encrypted_secret)
    if token:
        try:  # tell Google too, so the permission disappears from the user's account
            http.request_json("POST", REVOKE_URL, form={"token": token})
        except (http.HttpError, OSError) as exc:
            logger.info("Gmail token revoke failed (ignored): %s", exc)


def _access_token(connection: MailConnection) -> str:
    refresh_token = decrypt(connection.encrypted_secret)
    if refresh_token is None:
        raise MailAuthError("Stored Gmail authorization can't be read (encryption key changed)")
    try:
        tokens = http.request_json(
            "POST",
            TOKEN_URL,
            form={**_client(), "refresh_token": refresh_token, "grant_type": "refresh_token"},
        )
    except http.HttpError as exc:
        if exc.status in (400, 401):
            raise MailAuthError("Gmail access was revoked or expired") from None
        raise MailUnavailableError(str(exc)) from None
    return tokens["access_token"]


def _gmail_get(path: str, access_token: str, params: dict | None = None) -> dict:
    return http.request_json(
        "GET", f"{GMAIL_API}{path}", params=params, headers={"Authorization": f"Bearer {access_token}"}
    )


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def extract_body(payload: dict) -> str:
    """Prefer the text/plain part of a (possibly nested multipart) email, else strip the HTML part."""
    plain: list[str] = []
    rich: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            rich.append(html_to_text(_decode(data)))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    return tidy("\n".join(plain) if plain else "\n".join(rich))


def parse_message(raw: dict) -> tuple[MessageInput, datetime]:
    headers = {h["name"].lower(): h["value"] for h in raw.get("payload", {}).get("headers", [])}
    name, address = parseaddr(headers.get("from", ""))
    sender = f"{name} <{address}>" if name else address
    body = extract_body(raw.get("payload", {})) or raw.get("snippet", "")
    received = datetime.fromtimestamp(int(raw.get("internalDate", "0")) / 1000, tz=UTC)
    return MessageInput(body=body, subject=headers.get("subject", ""), sender=sender), received


def fetch(
    connection: MailConnection, *, since: datetime, limit: int, seen: Callable[[str], bool]
) -> list[FetchedMessage]:
    token = _access_token(connection)
    query = f"after:{int(since.timestamp())} -category:promotions -category:social ({SEARCH_TERMS})"
    try:
        listing = _gmail_get("/messages", token, {"q": query, "maxResults": limit})
        fetched = []
        for item in listing.get("messages", []):
            if seen(item["id"]):
                continue
            message, received = parse_message(_gmail_get(f"/messages/{item['id']}", token))
            fetched.append(FetchedMessage(item["id"], message, received))
    except http.HttpError as exc:
        if exc.status == 401:
            raise MailAuthError("Gmail access was revoked or expired") from None
        raise MailUnavailableError(str(exc)) from None
    return fetched
