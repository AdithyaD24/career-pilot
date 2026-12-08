"""Follow-up reminders: one email per user listing the follow-ups that are due.

Run by the worker. A job is reminded once per follow-up date (follow_up_reminded_on
remembers which date it was), so moving the date schedules a new reminder.
Only verified email addresses get reminders: we never email an address nobody
has proven they own.

"Due" is judged in each user's own timezone, and the email goes out from
REMINDER_HOUR local time, so nobody gets a reminder at midnight.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import send_email
from app.db.base import utcnow
from app.models import Job, User
from app.services.pipeline import CLOSED_STATUSES

logger = logging.getLogger(__name__)

REMINDER_HOUR = 8  # local time; the worker runs every few minutes, so the email arrives soon after


def local_now(user: User, now: datetime) -> datetime:
    return now.astimezone(ZoneInfo(user.timezone or "UTC"))


def due_jobs(db: Session, now: datetime) -> list[tuple[Job, User]]:
    """Jobs whose follow-up date has come in their owner's timezone, from REMINDER_HOUR on."""
    # Timezones run up to UTC+14, so no one's "today" is later than tomorrow in UTC.
    latest = (now + timedelta(days=1)).date()
    rows = db.execute(
        select(Job, User)
        .join(User, Job.user_id == User.id)
        .where(
            Job.follow_up_on.is_not(None),
            Job.follow_up_on <= latest,
            Job.status.not_in(CLOSED_STATUSES),
            or_(Job.follow_up_reminded_on.is_(None), Job.follow_up_reminded_on != Job.follow_up_on),
            User.is_active.is_(True),
            User.email_verified.is_(True),
            User.email_reminders.is_(True),
        )
        .order_by(Job.user_id, Job.follow_up_on)
    )
    due = []
    for job, user in rows:
        local = local_now(user, now)
        if local.hour >= REMINDER_HOUR and job.follow_up_on is not None and job.follow_up_on <= local.date():
            due.append((job, user))
    return due


def _email_body(user: User, jobs: list[Job], today: date) -> str:
    lines = []
    for job in jobs:
        assert job.follow_up_on is not None  # noqa: S101 (filtered in the query)
        days = (today - job.follow_up_on).days
        when = "today" if days == 0 else f"{days} day{'s' if days != 1 else ''} overdue"
        lines.append(f"- {job.role} at {job.company} ({when})")
    return (
        f"Hi {user.full_name},\n\nTime to follow up on:\n\n"
        + "\n".join(lines)
        + f"\n\nOpen CareerPilot: {get_settings().frontend_url}\n\n"
        "You can turn these emails off in Settings.\n"
    )


def send_due_reminders(session_factory: Callable[[], Session], now: datetime | None = None) -> int:
    """Email every user with due follow-ups. Returns how many emails were sent."""
    now = now or utcnow()
    sent = 0
    with session_factory() as db:
        users: dict[int, User] = {}
        jobs_by_user: dict[int, list[Job]] = defaultdict(list)
        for job, user in due_jobs(db, now):
            users[user.id] = user
            jobs_by_user[user.id].append(job)
        for user_id, jobs in jobs_by_user.items():
            user = users[user_id]
            count = len(jobs)
            try:
                send_email(
                    to=user.email,
                    subject=f"{count} follow-up{'s' if count != 1 else ''} due on CareerPilot",
                    body=_email_body(user, jobs, local_now(user, now).date()),
                )
            except Exception:
                logger.exception("Could not send the reminder email to user %s", user.id)
                continue  # try again on the next round
            for job in jobs:
                job.follow_up_reminded_on = job.follow_up_on
            db.commit()
            sent += 1
    return sent
