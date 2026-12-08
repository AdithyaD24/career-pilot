"""Timestamps of rate-limited actions (sign-ups per IP, confirmation emails, link lookups, ...).

Kept in the database, like login attempts, so the limits hold across every
worker process and replica without needing Redis. See services/rate_limit.py.
"""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class RateLimitEvent(Base):
    __tablename__ = "rate_limit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    # What was done by whom, e.g. "signup:203.0.113.7" or "verify-email:42".
    key: Mapped[str] = mapped_column(String(200), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
