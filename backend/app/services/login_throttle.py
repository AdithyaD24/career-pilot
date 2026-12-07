"""Brute-force protection for /auth/login.

Two limits, both over a sliding window (LOGIN_WINDOW_MINUTES):
- per email: stops guessing one account's password from many IPs
- per IP:    stops one client trying many accounts

A successful login clears that email's failures. The per-email limit means an
attacker can temporarily lock someone out by failing on purpose; that is the
usual trade-off, and the lock lifts on its own when the window passes.
"""

import math
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError
from app.db.base import as_utc, utcnow
from app.models import LoginAttempt


def _retry_after(db: Session, condition: ColumnElement[bool], since: datetime, window: timedelta) -> int:
    """Seconds until the oldest failure in the window expires, freeing up one attempt."""
    query = select(func.min(LoginAttempt.created_at)).where(condition, LoginAttempt.created_at >= since)
    oldest = db.scalar(query)
    if oldest is None:
        return 1
    return max(1, math.ceil((as_utc(oldest) + window - utcnow()).total_seconds()))


def check_allowed(db: Session, email: str, ip_address: str) -> None:
    """Raise TooManyRequestsError if this email or IP has failed too often recently."""
    settings = get_settings()
    window = timedelta(minutes=settings.login_window_minutes)
    since = utcnow() - window
    limits = [
        (LoginAttempt.email == email, settings.login_max_failures_per_email),
        (LoginAttempt.ip_address == ip_address, settings.login_max_failures_per_ip),
    ]
    for condition, limit in limits:
        failures = db.scalar(
            select(func.count()).select_from(LoginAttempt).where(condition, LoginAttempt.created_at >= since)
        )
        if failures is not None and failures >= limit:
            raise TooManyRequestsError(
                "Too many failed login attempts. Please try again later.",
                retry_after=_retry_after(db, condition, since, window),
            )


def record_failure(db: Session, email: str, ip_address: str) -> None:
    window = timedelta(minutes=get_settings().login_window_minutes)
    db.add(LoginAttempt(email=email, ip_address=ip_address))
    # Housekeeping: rows older than the window no longer matter.
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < utcnow() - window))
    db.commit()


def clear_failures(db: Session, email: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email))
    db.commit()
