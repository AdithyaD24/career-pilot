from dataclasses import dataclass, field

from app.models import JobStatus


@dataclass(frozen=True)
class MessageInput:
    """An email or pasted message. All of it is untrusted text."""

    body: str
    subject: str = ""
    sender: str = ""  # e.g. 'Acme Careers <jobs@acme.com>'


@dataclass(frozen=True)
class KnownJob:
    id: int
    company: str
    role: str
    status: JobStatus


@dataclass
class Classification:
    is_job_related: bool
    status: JobStatus | None = None
    company: str = ""
    role: str = ""
    job_id: int | None = None  # one of the user's jobs, if the message is about it
    confidence: float = 0.0  # 0..1
    reason: str = ""
    classifier: str = "rules"
    extra: dict = field(default_factory=dict)
