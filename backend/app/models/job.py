"""SQLAlchemy ORM model: how a job is stored in the database."""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import JSON, Date, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class JobStatus(StrEnum):
    """Pipeline stages, in order. The last two are outcomes that can happen at any point."""

    saved = "saved"  # wishlist: not applied yet
    applied = "applied"  # application submitted, waiting to hear back
    in_review = "in_review"  # shortlisted / recruiter reviewing / screening call scheduled
    assessment = "assessment"  # online test, take-home assignment
    interview = "interview"
    offer = "offer"  # offer received
    accepted = "accepted"  # offer accepted
    rejected = "rejected"
    withdrawn = "withdrawn"  # the candidate withdrew


class WorkMode(StrEnum):
    remote = "remote"
    hybrid = "hybrid"
    onsite = "onsite"


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Every job belongs to one user; deleting the user deletes their jobs.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company: Mapped[str] = mapped_column(String(120), index=True)
    role: Mapped[str] = mapped_column(String(160))
    # Location, work mode, salary and skills are optional: jobs created automatically
    # from an email ("Thanks for applying to X") usually don't include them.
    location: Mapped[str] = mapped_column(String(120), default="")
    work_mode: Mapped[WorkMode | None] = mapped_column(Enum(WorkMode, name="work_mode"), nullable=True)
    # Stored as a plain string (native_enum=False) so adding a stage later is a code
    # change, not a PostgreSQL ALTER TYPE migration. Pydantic validates the values.
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False, length=20, create_constraint=False), index=True
    )
    min_ctc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_ctc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # A JSON list works on both SQLite and PostgreSQL, with no comma-string parsing.
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # The posting's text (filled from a job link or pasted), used by "Tailor resume".
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    follow_up_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The follow_up_on date we last sent a reminder for, so each date is reminded once.
    follow_up_reminded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
