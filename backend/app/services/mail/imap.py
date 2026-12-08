"""Any other mail provider (Yahoo, iCloud, Zoho, AOL, Fastmail, ...) over IMAP, read-only.

The user gives their email address and an *app password* (a separate password
their provider creates for one app; the normal password usually won't work and
should never be shared). It is stored encrypted, like the OAuth tokens.

Safety:
- Only IMAP over TLS on port 993, with the certificate checked.
- The server must be on the public internet (app/core/netguard.py), so the
  feature can't be used to probe the network the API runs in.
- The mailbox is opened read-only and messages are fetched with BODY.PEEK, so
  nothing is marked as read, moved or deleted.
"""

import contextlib
import email
import email.policy
import imaplib
import logging
import socket
import ssl
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt
from app.core.errors import BadRequestError
from app.core.netguard import BlockedAddressError, resolve_public
from app.db.base import utcnow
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

LABEL = "Email (IMAP)"
PORT = 993
TIMEOUT = 20  # seconds per network operation
MAX_MESSAGE_BYTES = 256 * 1024  # enough for the text of any recruiter email
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# IMAP servers of common providers, so most people only type their address.
KNOWN_HOSTS = {
    "gmail.com": "imap.gmail.com",
    "googlemail.com": "imap.gmail.com",
    "yahoo.com": "imap.mail.yahoo.com",
    "yahoo.co.in": "imap.mail.yahoo.com",
    "yahoo.co.uk": "imap.mail.yahoo.com",
    "ymail.com": "imap.mail.yahoo.com",
    "rocketmail.com": "imap.mail.yahoo.com",
    "icloud.com": "imap.mail.me.com",
    "me.com": "imap.mail.me.com",
    "mac.com": "imap.mail.me.com",
    "zoho.com": "imap.zoho.com",
    "zohomail.com": "imap.zoho.com",
    "zohomail.in": "imap.zoho.in",
    "aol.com": "imap.aol.com",
    "fastmail.com": "imap.fastmail.com",
    "fastmail.fm": "imap.fastmail.com",
    "gmx.com": "imap.gmx.com",
    "gmx.net": "imap.gmx.net",
    "yandex.com": "imap.yandex.com",
}
# Microsoft turned off password sign-in for IMAP on these; Outlook sync (OAuth) works instead.
MICROSOFT_DOMAINS = {"outlook.com", "hotmail.com", "live.com", "msn.com", "outlook.in", "hotmail.co.uk"}


def is_configured() -> bool:
    return get_settings().imap_enabled


def suggest_host(address: str) -> str | None:
    return KNOWN_HOSTS.get(address.rpartition("@")[2].lower())


class _PinnedIMAP4SSL(imaplib.IMAP4_SSL):
    """IMAP over TLS to an address checked in advance; the certificate is still checked for `host`."""

    def __init__(self, host: str, address: str) -> None:
        self._address = address
        super().__init__(host, PORT, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        sock = socket.create_connection((self._address, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


def _open(host: str, username: str, password: str) -> imaplib.IMAP4_SSL:
    """Connect and sign in. Raises BlockedAddressError, imaplib.IMAP4.error or OSError."""
    client = _PinnedIMAP4SSL(host, resolve_public(host, PORT))
    try:
        client.login(username, password)
    except Exception:
        _close(client)
        raise
    return client


def _close(client: imaplib.IMAP4) -> None:
    with contextlib.suppress(imaplib.IMAP4.error, OSError):
        client.logout()


def connect(
    db: Session, user_id: int, address: str, password: str, host: str | None, username: str | None
) -> MailConnection:
    """Check the details by signing in, then save them."""
    domain = address.rpartition("@")[2].lower()
    if domain in MICROSOFT_DOMAINS:
        raise BadRequestError("For Outlook, Hotmail and Live addresses, use “Connect Outlook” instead.")
    host = (host or suggest_host(address) or "").strip().lower()
    if not host:
        raise BadRequestError(f"Enter the IMAP server for {domain} (your provider's help pages list it).")
    username = username or address
    try:
        client = _open(host, username, password)
        try:
            status, _ = client.select("INBOX", readonly=True)
            if status != "OK":
                raise BadRequestError("Signed in, but the inbox could not be opened.")
        finally:
            _close(client)
    except BlockedAddressError as exc:
        raise BadRequestError(f"{exc}. Enter your provider's public IMAP server.") from None
    except imaplib.IMAP4.error:
        raise BadRequestError(
            "The mail server didn't accept that email and password. Most providers need an "
            "app password for this: create one in your email account's security settings."
        ) from None
    except (OSError, ssl.SSLError):
        raise BadRequestError(f"Could not connect to {host} on port {PORT} (IMAP over TLS).") from None
    return save_connection(
        db,
        user_id,
        MailProvider.imap,
        account_email=address,
        secret=password,
        settings={"host": host, "port": PORT, "username": username},
    )


def revoke(connection: MailConnection) -> None:
    """Nothing to revoke: the app password stays valid until the user deletes it at their provider."""


def _search_criteria(since: datetime) -> list[str]:
    """SINCE <date> and any hiring word: OR TEXT a OR TEXT b ... TEXT z."""
    criteria = ["SINCE", f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"]
    for word in SEARCH_WORDS[:-1]:
        criteria += ["OR", "TEXT", word]
    return [*criteria, "TEXT", SEARCH_WORDS[-1]]


def _text_of(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):  # unknown charset or broken encoding
        payload = part.get_payload(decode=True)
        content = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else ""
    return html_to_text(content) if part.get_content_type() == "text/html" else content


def parse_message(raw: bytes) -> tuple[MessageInput, datetime]:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert isinstance(message, EmailMessage)  # noqa: S101 (policy.default always builds these)
    name, address = parseaddr(str(message.get("from", "")))
    sender = f"{name} <{address}>" if name else address
    try:
        received = parsedate_to_datetime(str(message.get("date", "")))
        received = received if received.tzinfo else received.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        received = utcnow()
    body = tidy(_text_of(message))
    return MessageInput(body=body, subject=str(message.get("subject", "")), sender=sender), received


def _raw_bytes(data: list) -> bytes | None:
    """The message bytes out of imaplib's FETCH response: [(b'1 (UID 5 BODY[]<0> {123}', b'...'), b')']."""
    for item in data:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], bytes):
            return item[1]
    return None


def fetch(
    connection: MailConnection, *, since: datetime, limit: int, seen: Callable[[str], bool]
) -> list[FetchedMessage]:
    password = decrypt(connection.encrypted_secret)
    if password is None:
        raise MailAuthError("The saved password can't be read (encryption key changed)")
    host = connection.settings.get("host", "")
    username = connection.settings.get("username") or connection.account_email
    try:
        client = _open(host, username, password)
    except imaplib.IMAP4.error:
        raise MailAuthError("The mail server no longer accepts the saved app password") from None
    except BlockedAddressError as exc:
        raise MailAuthError(str(exc)) from None
    except (OSError, ssl.SSLError) as exc:
        raise MailUnavailableError(f"Could not connect to {host}: {exc}") from None

    fetched: list[FetchedMessage] = []
    try:
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise MailUnavailableError("The inbox could not be opened")
        # UIDs are only unique together with the mailbox's UIDVALIDITY.
        validity = (client.response("UIDVALIDITY")[1] or [b"0"])[0]
        validity = validity.decode() if isinstance(validity, bytes) else str(validity)
        status, data = client.uid("SEARCH", None, *_search_criteria(since))
        if status != "OK":
            raise MailUnavailableError("The mail server could not search the inbox")
        uids = sorted((int(uid) for uid in (data[0] or b"").split()), reverse=True)  # newest first
        for uid in uids:
            external_id = f"{validity}:{uid}"
            if seen(external_id):
                continue
            status, data = client.uid("FETCH", str(uid), f"(BODY.PEEK[]<0.{MAX_MESSAGE_BYTES}>)")
            raw = _raw_bytes(data) if status == "OK" else None
            if raw is None:
                continue
            message, received = parse_message(raw)
            fetched.append(FetchedMessage(external_id, message, received))
            if len(fetched) >= limit:
                break
    except imaplib.IMAP4.error as exc:
        raise MailUnavailableError(f"IMAP error: {exc}") from None
    except (OSError, ssl.SSLError) as exc:
        raise MailUnavailableError(f"Connection to {host} failed: {exc}") from None
    finally:
        _close(client)
    return fetched
