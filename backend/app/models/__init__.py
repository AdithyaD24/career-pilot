# Import every model here so `Base.metadata` knows all tables (Alembic relies on this).
from app.models.activity import (
    EventSource,
    InboundMessage,
    JobEvent,
    MailConnection,
    MailProvider,
    MessageOutcome,
    MessageSource,
)
from app.models.job import Job, JobStatus, WorkMode
from app.models.login_attempt import LoginAttempt
from app.models.password_reset import PasswordResetToken
from app.models.rate_limit import RateLimitEvent
from app.models.session import UserSession
from app.models.user import User

__all__ = [
    "EventSource",
    "InboundMessage",
    "Job",
    "JobEvent",
    "JobStatus",
    "LoginAttempt",
    "MailConnection",
    "MailProvider",
    "MessageOutcome",
    "MessageSource",
    "PasswordResetToken",
    "RateLimitEvent",
    "User",
    "UserSession",
    "WorkMode",
]
