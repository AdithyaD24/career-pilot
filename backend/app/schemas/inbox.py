"""Schemas for the automatic pipeline: messages, suggestions, history and Gmail."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import EventSource, JobStatus, MessageOutcome, MessageSource
from app.schemas.job import JobRead


class PasteMessage(BaseModel):
    """A recruiter email or message the user pasted in."""

    model_config = ConfigDict(str_strip_whitespace=True)

    body: str = Field(min_length=10, max_length=20_000)
    subject: str = Field(default="", max_length=500)
    sender: str = Field(default="", max_length=320, description="e.g. 'Acme Careers <jobs@acme.com>'")


class InboundMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: MessageSource
    sender: str
    subject: str
    snippet: str
    received_at: datetime
    detected_status: JobStatus | None
    detected_company: str
    detected_role: str
    confidence: float
    classifier: str
    reason: str
    outcome: MessageOutcome
    job_id: int | None
    job_company: str | None = None
    job_role: str | None = None
    # The status change this message made, if it can still be undone.
    event_id: int | None = None


class InboundMessagePage(BaseModel):
    items: list[InboundMessageRead]
    total: int


class ConfirmSuggestion(BaseModel):
    """Accept a suggestion. Leave fields out to use what was detected."""

    job_id: int | None = Field(default=None, description="Apply to this job instead of the detected one")
    status: JobStatus | None = Field(default=None, description="Use this stage instead of the detected one")
    create_job: bool = Field(default=False, description="Create a new job from the message")


class JobEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    from_status: JobStatus | None
    to_status: JobStatus
    source: EventSource
    message_id: int | None
    message_subject: str | None = None
    undone: bool
    can_undo: bool = False
    created_at: datetime


class GmailConnect(BaseModel):
    code: str = Field(min_length=10, max_length=2048, description="Authorization code from Google sign-in")


class GmailStatus(BaseModel):
    available: bool  # Gmail sync is configured on the server
    connected: bool
    google_email: str | None = None
    last_synced_at: datetime | None = None
    last_error: str = ""
    messages_processed: int = 0
    syncing: bool = False
    ai_enabled: bool  # an Ollama model is configured
    ai_model: str | None = None


class UndoResult(BaseModel):
    job: JobRead | None = Field(description="The job after the undo; null if the job was removed")
