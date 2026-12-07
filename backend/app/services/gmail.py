"""Read-only Gmail sync.

Flow:
1. The frontend asks Google for an *authorization code* with the
   `gmail.readonly` scope (Google's popup; the user sees exactly what is shared).
2. POST /integrations/gmail/connect sends the code here; we exchange it for a
   refresh token (with our client secret) and store it encrypted.
3. A sync (button, or the worker every few minutes) gets a short-lived access
   token, lists recent job-related emails, and feeds each one to
   inbox.process_message. Message ids are remembered, so nothing is read twice.

Only a short snippet of job-related emails is stored; unrelated emails leave
nothing but their id.
"""

import base64
import html
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import http
from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.db.base import as_utc, utcnow
from app.models import GmailConnection, MessageSource
from app.services import inbox
from app.services.classifier import MessageInput

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a password)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
STALE_SYNC = timedelta(minutes=10)  # a sync "running" longer than this is assumed to have crashed

# Gmail search: skip promotions/social and only fetch mail that looks hiring-related.
SEARCH_TERMS = (
    "application OR applying OR applied OR interview OR offer OR candidate OR candidacy OR "
    "position OR role OR assessment OR recruiter OR recruiting OR hiring OR shortlisted OR onboarding"
)


class GmailAuthError(Exception):
    """The stored authorization no longer works (revoked or expired): the user must reconnect."""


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


def get_connection(db: Session, user_id: int) -> GmailConnection | None:
    return db.scalar(select(GmailConnection).where(GmailConnection.user_id == user_id))


def connect(db: Session, user_id: int, code: str) -> GmailConnection:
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
    profile = _gmail_get("/profile", tokens["access_token"])

    connection = get_connection(db, user_id) or GmailConnection(user_id=user_id)
    connection.google_email = str(profile.get("emailAddress", ""))[:320]
    connection.encrypted_refresh_token = encrypt(refresh_token)
    connection.last_error = ""
    db.add(connection)
    db.commit()
    return connection


def disconnect(db: Session, user_id: int) -> None:
    connection = get_connection(db, user_id)
    if connection is None:
        return
    token = decrypt(connection.encrypted_refresh_token)
    if token:
        try:  # tell Google too, so the permission disappears from the user's account
            http.request_json("POST", REVOKE_URL, form={"token": token})
        except (http.HttpError, OSError) as exc:
            logger.info("Gmail token revoke failed (ignored): %s", exc)
    db.delete(connection)
    db.commit()


def _access_token(connection: GmailConnection) -> str:
    refresh_token = decrypt(connection.encrypted_refresh_token)
    if refresh_token is None:
        raise GmailAuthError("Stored Gmail authorization can't be read (encryption key changed)")
    try:
        tokens = http.request_json(
            "POST",
            TOKEN_URL,
            form={**_client(), "refresh_token": refresh_token, "grant_type": "refresh_token"},
        )
    except http.HttpError as exc:
        if exc.status in (400, 401):
            raise GmailAuthError("Gmail access was revoked or expired") from None
        raise
    return tokens["access_token"]


def _gmail_get(path: str, access_token: str, params: dict | None = None) -> dict:
    return http.request_json(
        "GET", f"{GMAIL_API}{path}", params=params, headers={"Authorization": f"Bearer {access_token}"}
    )


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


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
            rich.append(_html_to_text(_decode(data)))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    text = "\n".join(plain) if plain else "\n".join(rich)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def parse_message(raw: dict) -> tuple[MessageInput, datetime]:
    headers = {h["name"].lower(): h["value"] for h in raw.get("payload", {}).get("headers", [])}
    name, address = parseaddr(headers.get("from", ""))
    sender = f"{name} <{address}>" if name else address
    body = extract_body(raw.get("payload", {})) or raw.get("snippet", "")
    received = datetime.fromtimestamp(int(raw.get("internalDate", "0")) / 1000, tz=UTC)
    return MessageInput(body=body, subject=headers.get("subject", ""), sender=sender), received


def _claim(db: Session, connection: GmailConnection) -> bool:
    """Mark the connection as syncing, unless another sync is already running."""
    now = utcnow()
    started = GmailConnection.sync_started_at
    claimed = db.execute(
        update(GmailConnection)
        .where(
            GmailConnection.id == connection.id,
            started.is_(None) | (started < now - STALE_SYNC),
        )
        .values(sync_started_at=now)
    ).rowcount
    db.commit()
    db.refresh(connection)
    return claimed == 1


def sync_connection(db: Session, connection: GmailConnection) -> int:
    """Fetch and process new emails. Returns how many were processed."""
    if not _claim(db, connection):
        return 0
    settings = get_settings()
    processed = 0
    try:
        token = _access_token(connection)
        if connection.last_synced_at:
            since = as_utc(connection.last_synced_at) - timedelta(days=1)  # overlap; ids dedupe
        else:
            since = utcnow() - timedelta(days=settings.gmail_initial_lookback_days)
        query = f"after:{int(since.timestamp())} -category:promotions -category:social ({SEARCH_TERMS})"
        limit = settings.gmail_max_messages_per_sync
        listing = _gmail_get("/messages", token, {"q": query, "maxResults": limit})
        ids = [m["id"] for m in listing.get("messages", [])]

        fetched = []
        for message_id in ids:
            if inbox.find_message(db, connection.user_id, MessageSource.gmail, message_id):
                continue
            fetched.append((message_id, *parse_message(_gmail_get(f"/messages/{message_id}", token))))
        # Oldest first, so "applied" is seen before "interview" before "offer".
        for message_id, message, received in sorted(fetched, key=lambda item: item[2]):
            try:
                inbox.process_message(
                    db,
                    connection.user_id,
                    message,
                    source=MessageSource.gmail,
                    external_id=message_id,
                    received_at=received,
                )
                processed += 1
            except IntegrityError:
                db.rollback()  # processed concurrently by another sync

        connection.last_synced_at = utcnow()
        connection.last_error = ""
        connection.messages_processed += processed
    except GmailAuthError as exc:
        connection.last_error = f"{exc}. Please reconnect Gmail."
    except (http.HttpError, OSError) as exc:
        logger.warning("Gmail sync failed for user %s: %s", connection.user_id, exc)
        connection.last_error = "Could not reach Gmail. Will retry on the next sync."
    finally:
        connection.sync_started_at = None
        db.commit()
    return processed


def sync_user(session_factory: Callable[[], Session], user_id: int) -> None:
    """Entry point for background tasks: uses its own session (the request's one is closed by then)."""
    with session_factory() as db:
        connection = get_connection(db, user_id)
        if connection is not None:
            sync_connection(db, connection)


def sync_all(session_factory: Callable[[], Session]) -> int:
    """Sync every connected account. Used by the worker."""
    with session_factory() as db:
        user_ids = list(db.scalars(select(GmailConnection.user_id)))
    total = 0
    for user_id in user_ids:
        with session_factory() as db:
            connection = get_connection(db, user_id)
            if connection is not None:
                total += sync_connection(db, connection)
    return total
