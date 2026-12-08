"""Weekly activity for the charts."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import EventSource, Job, JobEvent, JobStatus, User
from app.services import timeline

# A Wednesday. Weeks start on Monday 7 Dec 2026.
NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def add_history(db: Session, user: User, changes: list[tuple[JobStatus, datetime, bool]]) -> Job:
    job = Job(user_id=user.id, company="Acme", role="Dev", status=changes[-1][0], skills=[])
    db.add(job)
    db.flush()
    previous = None
    for status, when, undone in changes:
        db.add(
            JobEvent(
                job_id=job.id,
                from_status=previous,
                to_status=status,
                source=EventSource.manual,
                undone=undone,
                created_at=when,
            )
        )
        previous = status
    db.commit()
    return job


def test_weekly_activity_counts_first_milestones(db_session: Session):
    user = User(email="t@example.com", full_name="T")
    db_session.add(user)
    db_session.flush()
    last_week = NOW - timedelta(weeks=1)
    add_history(
        db_session,
        user,
        [
            (JobStatus.saved, last_week - timedelta(days=1), False),
            (JobStatus.applied, last_week, False),
            (JobStatus.interview, NOW - timedelta(hours=2), False),
            (JobStatus.applied, NOW - timedelta(hours=1), False),  # moved back...
            (JobStatus.interview, NOW, False),  # ...and forward again: still one interview
        ],
    )
    add_history(
        db_session,
        user,
        [(JobStatus.applied, NOW, False), (JobStatus.offer, NOW, True)],  # the offer was undone
    )
    add_history(db_session, user, [(JobStatus.rejected, NOW - timedelta(weeks=20), False)])  # too old

    result = timeline.weekly_activity(db_session, user, weeks=4, now=NOW)
    assert [week.week_start.isoformat() for week in result.weeks] == [
        "2026-11-16",
        "2026-11-23",
        "2026-11-30",
        "2026-12-07",
    ]
    previous, current = result.weeks[-2], result.weeks[-1]
    assert (previous.applied, previous.responses) == (1, 0)
    assert (current.applied, current.responses, current.interviews, current.offers) == (1, 1, 1, 0)
    assert sum(week.rejections for week in result.weeks) == 0


def test_weeks_follow_the_users_timezone(db_session: Session):
    user = User(email="tz@example.com", full_name="Tz", timezone="Asia/Kolkata")
    db_session.add(user)
    db_session.flush()
    # Sunday 6 Dec 20:00 UTC is already Monday 7 Dec 01:30 in India: this week, not last.
    add_history(db_session, user, [(JobStatus.applied, datetime(2026, 12, 6, 20, tzinfo=UTC), False)])
    result = timeline.weekly_activity(db_session, user, weeks=4, now=NOW)
    assert result.timezone == "Asia/Kolkata" and result.weeks[-1].applied == 1


def test_timeline_endpoint(auth_client):
    auth_client.post("/api/v1/jobs", json={"company": "Acme", "role": "Dev", "status": "applied"})
    response = auth_client.get("/api/v1/analytics/timeline", params={"weeks": 8})
    assert response.status_code == 200
    weeks = response.json()["weeks"]
    assert len(weeks) == 8 and weeks[-1]["applied"] == 1
    assert auth_client.get("/api/v1/analytics/timeline", params={"weeks": 100}).status_code == 422
