"""What every mail provider shares: the fetched-message shape, errors and text helpers."""

import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.models import MailConnection
from app.services.classifier import MessageInput

# Most body text the classifier needs; long newsletters are cut here.
MAX_BODY_CHARS = 20_000

# Hiring-related words. Gmail and IMAP search the server with them; Outlook filters locally.
SEARCH_WORDS = (
    "application",
    "applying",
    "applied",
    "interview",
    "offer",
    "candidate",
    "candidacy",
    "position",
    "role",
    "assessment",
    "recruiter",
    "recruiting",
    "hiring",
    "shortlisted",
    "onboarding",
)
_JOB_WORDS = re.compile(r"\b(" + "|".join(SEARCH_WORDS) + r")\b", re.I)


class MailAuthError(Exception):
    """The stored authorization no longer works (revoked, expired, password changed): reconnect."""


class MailUnavailableError(Exception):
    """The provider could not be reached or failed; try again on the next sync."""


@dataclass
class FetchedMessage:
    external_id: str  # the provider's id, unique per mailbox
    message: MessageInput
    received_at: datetime


class Provider(Protocol):
    """A mail provider module (gmail, outlook, imap) implements these."""

    LABEL: str

    def is_configured(self) -> bool: ...

    def fetch(
        self, connection: MailConnection, *, since: datetime, limit: int, seen: Callable[[str], bool]
    ) -> list[FetchedMessage]:
        """Return up to `limit` job-related messages received after `since`, skipping ids `seen` knows."""
        ...

    def revoke(self, connection: MailConnection) -> None:
        """Best effort: tell the provider to forget our access. Never raises."""
        ...


def html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h\d>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def tidy(text: str) -> str:
    """Collapse runs of blank lines and trim; cap the length."""
    text = re.sub(r"[ \t\r\f\v]+\n", "\n", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()[:MAX_BODY_CHARS]


def looks_job_related(message: MessageInput) -> bool:
    """Cheap first filter before the classifier (which may run an AI model)."""
    return bool(_JOB_WORDS.search(message.subject) or _JOB_WORDS.search(message.body[:5000]))
