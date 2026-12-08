"""Pipeline activity: inbound messages (emails, pasted texts) and status changes.

Every status change, manual or automatic, is recorded as a JobEvent. That gives
the user a history per job and makes automatic changes reversible ("undo").
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.models.job import Job, JobStatus


class MailProvider(StrEnum):
    """Where synced emails come from."""

    gmail = "gmail"  # Google OAuth, Gmail API
    outlook = "outlook"  # Microsoft OAuth, Microsoft Graph (Outlook.com, Hotmail, Microsoft 365)
    imap = "imap"  # any other provider, with an app password (Yahoo, iCloud, Zoho, ...)


class MessageSource(StrEnum):
    gmail = "gmail"
    outlook = "outlook"
    imap = "imap"
    paste = "paste"


class MessageOutcome(StrEnum):
    applied = "applied"  # status was changed automatically
    created = "created"  # a new job was created from the message
    suggested = "suggested"  # waiting for the user to confirm
    confirmed = "confirmed"  # the user accepted the suggestion
    dismissed = "dismissed"  # the user rejected the suggestion
    no_change = "no_change"  # about a known job, but nothing new (same or older stage)
    ignored = "ignored"  # not about a job application


class EventSource(StrEnum):
    manual = "manual"
    message = "message"  # automatic, from an inbound message
    undo = "undo"
    imported = "import"  # added from a CSV file


def _str_enum(enum: type[StrEnum], length: int = 20) -> Enum:
    return Enum(enum, native_enum=False, length=length, create_constraint=False)


class InboundMessage(Base):
    """An email or message the classifier looked at. Only a short snippet is kept, never the full body."""

    __tablename__ = "inbound_messages"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source: Mapped[MessageSource] = mapped_column(_str_enum(MessageSource))
    # The provider's message id, so a sync never processes the same email twice. Null for pasted text.
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sender: Mapped[str] = mapped_column(String(320), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    detected_status: Mapped[JobStatus | None] = mapped_column(_str_enum(JobStatus), nullable=True)
    detected_company: Mapped[str] = mapped_column(String(120), default="")
    detected_role: Mapped[str] = mapped_column(String(160), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    classifier: Mapped[str] = mapped_column(String(80), default="")  # "rules" or "ollama:<model>"
    reason: Mapped[str] = mapped_column(String(500), default="")

    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    outcome: Mapped[MessageOutcome] = mapped_column(_str_enum(MessageOutcome), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobEvent(Base):
    """One status change of one job."""

    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[JobStatus | None] = mapped_column(_str_enum(JobStatus), nullable=True)
    to_status: Mapped[JobStatus] = mapped_column(_str_enum(JobStatus))
    source: Mapped[EventSource] = mapped_column(_str_enum(EventSource))
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbound_messages.id", ondelete="SET NULL"), nullable=True
    )
    undone: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[Job] = relationship()


class MailConnection(Base):
    """A user's read-only access to one mailbox. The secret is encrypted at rest.

    One connection per provider per user. The secret is an OAuth refresh token for
    Gmail and Outlook, or the app password for IMAP.
    """

    __tablename__ = "mail_connections"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[MailProvider] = mapped_column(_str_enum(MailProvider))
    account_email: Mapped[str] = mapped_column(String(320))
    encrypted_secret: Mapped[str] = mapped_column(Text)
    # Provider details that aren't secret. IMAP: {"host", "port", "username"}.
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    # Set while a sync runs, so two syncs (button + worker) do not overlap.
    sync_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    messages_processed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
