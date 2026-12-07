"""Recording status changes, so every job has a history and automatic changes can be undone."""

from sqlalchemy.orm import Session

from app.models import EventSource, Job, JobEvent, JobStatus


def change_status(
    db: Session,
    job: Job,
    new_status: JobStatus,
    source: EventSource,
    message_id: int | None = None,
) -> JobEvent | None:
    """Set the job's status and record the change. Returns None if nothing changed. Doesn't commit."""
    if job.status == new_status and job.id is not None:
        return None
    event = JobEvent(
        job=job,
        from_status=job.status if job.id is not None else None,
        to_status=new_status,
        source=source,
        message_id=message_id,
    )
    job.status = new_status
    db.add(event)
    return event
