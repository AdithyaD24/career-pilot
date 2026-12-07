"""Pipeline activity: inbound messages (emails, pasted texts) and status changes.

Every status change, manual or automatic, is recorded as a JobEvent. That gives
the user a history per job and makes automatic changes reversible ("undo").
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.models.job import Job, JobStatus


class MessageSource(StrEnum):
    gmail = "gmail"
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


def _str_enum(enum: type[StrEnum], length: int = 20) -> Enum:
    return Enum(enum, native_enum=False, length=length, create_constraint=False)


class InboundMessage(Base):
    """An email or message the classifier looked at. Only a short snippet is kept, never the full body."""

    __tablename__ = "inbound_messages"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source: Mapped[MessageSource] = mapped_column(_str_enum(MessageSource))
    # Gmail message id, so a sync never processes the same email twice. Null for pasted text.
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


class GmailConnection(Base):
    """A user's Gmail read-only authorization. The refresh token is encrypted at rest."""

    __tablename__ = "gmail_connections"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    google_email: Mapped[str] = mapped_column(String(320))
    encrypted_refresh_token: Mapped[str] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default="")
    # Set while a sync runs, so two syncs (button + worker) do not overlap.
    sync_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    messages_processed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
