"""Job use-cases: everything the API can do with jobs, independent of HTTP.

Routes call these functions; these functions talk to the database. They
raise domain errors (NotFoundError, ...) rather than HTTPException, so the
same code could be reused from a CLI, a background worker or a test.

Every function takes the owner's user_id and filters by it. This is the
authorization rule: a user can only ever see or change their own jobs.
"""

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailedError
from app.models import EventSource, Job, JobStatus
from app.schemas import Analytics, JobCreate, JobRead, JobUpdate
from app.services.activity import change_status
from app.services.matching import calculate_match
from app.services.pipeline import ACTIVE_STATUSES


def to_read(job: Job, user_skills: list[str]) -> JobRead:
    """Convert an ORM row into the API response, adding the match score against the user's skills.

    No score when either side lists no skills: "0% match" would be misleading.
    """
    score = calculate_match(job.skills, user_skills) if job.skills and user_skills else None
    fields = {name: getattr(job, name) for name in JobRead.model_fields if name != "match_score"}
    return JobRead(**fields, match_score=score)


def list_jobs(
    db: Session,
    user_id: int,
    *,
    status: JobStatus | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Job], int]:
    query = select(Job).where(Job.user_id == user_id)
    if status:
        query = query.where(Job.status == status)
    if search:
        term = search.strip()
        # Case-insensitive LIKE; autoescape treats % and _ in user input literally.
        # Skills are stored as JSON, so we cast them to text to search inside the list.
        query = query.where(
            or_(
                Job.company.icontains(term, autoescape=True),
                Job.role.icontains(term, autoescape=True),
                cast(Job.skills, String).icontains(term, autoescape=True),
            )
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(limit).offset(offset))
    return list(rows), total


def get_job(db: Session, user_id: int, job_id: int) -> Job:
    job = db.get(Job, job_id)
    # Someone else's job is reported as "not found", not "forbidden",
    # so users can't discover which ids exist.
    if job is None or job.user_id != user_id:
        raise NotFoundError(f"Job {job_id} not found")
    return job


def create_job(
    db: Session, user_id: int, payload: JobCreate, source: EventSource = EventSource.manual
) -> Job:
    values = payload.model_dump()
    status = values.pop("status")
    job = Job(**values, user_id=user_id)
    db.add(job)
    change_status(db, job, status, source)  # records the first history entry
    db.commit()
    db.refresh(job)
    return job


def update_job(db: Session, user_id: int, job_id: int, payload: JobUpdate) -> Job:
    job = get_job(db, user_id, job_id)
    changes = payload.model_dump(exclude_unset=True)  # only fields the client actually sent

    min_ctc = changes.get("min_ctc", job.min_ctc)
    max_ctc = changes.get("max_ctc", job.max_ctc)
    if min_ctc is not None and max_ctc is not None and max_ctc < min_ctc:
        raise ValidationFailedError("max_ctc must be greater than or equal to min_ctc")

    new_status = changes.pop("status", None)
    for field, value in changes.items():
        setattr(job, field, value)
    if new_status is not None:
        change_status(db, job, new_status, EventSource.manual)
    db.commit()
    db.refresh(job)
    return job


def delete_job(db: Session, user_id: int, job_id: int) -> None:
    db.delete(get_job(db, user_id, job_id))
    db.commit()


def build_analytics(db: Session, user_id: int, user_skills: list[str]) -> Analytics:
    # Let the database do the counting instead of loading every row.
    mine = Job.user_id == user_id
    counts = dict(db.execute(select(Job.status, func.count()).where(mine).group_by(Job.status)).all())
    scores = [
        calculate_match(skills, user_skills)
        for skills in db.scalars(select(Job.skills).where(mine))
        if skills and user_skills  # no score without skills on both sides
    ]
    pipeline = {status: counts.get(status, 0) for status in JobStatus}
    applied_total = sum(pipeline.values()) - pipeline[JobStatus.saved]
    # Any answer at all: everything past "applied" except the candidate's own withdrawal.
    responded = applied_total - pipeline[JobStatus.applied] - pipeline[JobStatus.withdrawn]

    return Analytics(
        total=sum(pipeline.values()),
        active=sum(pipeline[status] for status in ACTIVE_STATUSES),
        interviews=pipeline[JobStatus.interview],
        offers=pipeline[JobStatus.offer] + pipeline[JobStatus.accepted],
        average_match=round(sum(scores) / len(scores)) if scores else 0,
        response_rate=round(100 * responded / applied_total) if applied_total else 0,
        pipeline=pipeline,
    )
