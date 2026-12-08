"""Weekly activity for the charts: applications sent and answers received, week by week.

Built from the status history (job_events), so it reflects when things actually
happened, including dates kept from a CSV import. For each job only the *first*
time it reached a milestone counts: moving a job to "Interview" twice is one
interview, and undone changes don't count at all.

Weeks start on Monday in the user's timezone.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import as_utc, utcnow
from app.models import EventSource, Job, JobEvent, JobStatus, User
from app.schemas import Timeline, WeekActivity

RESPONSES = {
    JobStatus.in_review,
    JobStatus.assessment,
    JobStatus.interview,
    JobStatus.offer,
    JobStatus.accepted,
    JobStatus.rejected,
}
# Series name -> the statuses that mark it. "applied" is anything past "saved".
MILESTONES: dict[str, set[JobStatus]] = {
    "applied": set(JobStatus) - {JobStatus.saved},
    "responses": RESPONSES,
    "interviews": {JobStatus.interview},
    "offers": {JobStatus.offer, JobStatus.accepted},
    "rejections": {JobStatus.rejected},
}


def weekly_activity(db: Session, user: User, weeks: int, now: datetime | None = None) -> Timeline:
    tz = ZoneInfo(user.timezone or "UTC")
    today = (now or utcnow()).astimezone(tz).date()
    first_week = today - timedelta(days=today.weekday(), weeks=weeks - 1)
    counts: dict[date, dict[str, int]] = {
        first_week + timedelta(weeks=i): dict.fromkeys(MILESTONES, 0) for i in range(weeks)
    }

    events = db.execute(
        select(JobEvent.job_id, JobEvent.to_status, JobEvent.created_at)
        .join(Job, Job.id == JobEvent.job_id)
        .where(Job.user_id == user.id, JobEvent.undone.is_(False), JobEvent.source != EventSource.undo)
        .order_by(JobEvent.created_at, JobEvent.id)
    )
    reached: set[tuple[int, str]] = set()  # (job, milestone) already counted
    start = datetime.combine(first_week, time(0), tzinfo=tz).astimezone(UTC)
    for job_id, status, created_at in events:
        when = as_utc(created_at)
        for name, statuses in MILESTONES.items():
            if status not in statuses or (job_id, name) in reached:
                continue
            reached.add((job_id, name))
            if when >= start:
                local = when.astimezone(tz).date()
                week = local - timedelta(days=local.weekday())
                if week in counts:
                    counts[week][name] += 1

    return Timeline(
        timezone=str(tz),
        weeks=[WeekActivity(week_start=week, **values) for week, values in counts.items()],
    )
