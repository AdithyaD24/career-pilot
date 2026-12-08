"""A small sliding-window rate limiter backed by the database.

    rate_limit.hit(db, f"signup:{ip}", Limit(10, timedelta(hours=1)), "Too many sign-ups...")

counts the events recorded under that key within the window, raises
TooManyRequestsError (HTTP 429 with Retry-After) when the limit is reached,
and records one more event otherwise. Several limits can be checked together,
e.g. "once a minute and five times a day": either one being reached blocks.
"""

import math
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import TooManyRequestsError
from app.db.base import as_utc, utcnow
from app.models import RateLimitEvent

# Events older than this are never needed again (no limit uses a longer window).
RETENTION = timedelta(days=2)


@dataclass(frozen=True)
class Limit:
    count: int
    window: timedelta


def _retry_after(db: Session, key: str, limit: Limit) -> int:
    """Seconds until enough old events leave the window to allow one more."""
    since = utcnow() - limit.window
    times = list(
        db.scalars(
            select(RateLimitEvent.created_at)
            .where(RateLimitEvent.key == key, RateLimitEvent.created_at >= since)
            .order_by(RateLimitEvent.created_at.desc())
            .limit(limit.count)
        )
    )
    if len(times) < limit.count:
        return 1
    freed_at = as_utc(times[-1]) + limit.window  # the oldest event that still counts
    return max(1, math.ceil((freed_at - utcnow()).total_seconds()))


def check(db: Session, key: str, limits: Limit | list[Limit], message: str) -> None:
    """Raise TooManyRequestsError if any limit is reached. Records nothing."""
    for limit in limits if isinstance(limits, list) else [limits]:
        since = utcnow() - limit.window
        count = db.scalar(
            select(func.count())
            .select_from(RateLimitEvent)
            .where(RateLimitEvent.key == key, RateLimitEvent.created_at >= since)
        )
        if (count or 0) >= limit.count:
            raise TooManyRequestsError(message, retry_after=_retry_after(db, key, limit))


def record(db: Session, key: str) -> None:
    db.add(RateLimitEvent(key=key))
    db.commit()


def hit(db: Session, key: str, limits: Limit | list[Limit], message: str) -> None:
    """Check the limits, then record the event."""
    check(db, key, limits, message)
    record(db, key)


def prune(db: Session) -> int:
    """Housekeeping for the worker: delete events too old to matter."""
    deleted = db.execute(delete(RateLimitEvent).where(RateLimitEvent.created_at < utcnow() - RETENTION))
    db.commit()
    return deleted.rowcount
