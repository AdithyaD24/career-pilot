"""Turn inbound messages into pipeline changes.

message ─► classify (AI + rules) ─► match one of the user's jobs
    ├─ not about a job application ............ ignored
    ├─ known job, later stage, confident ...... status changed automatically (undoable)
    ├─ known job, same/earlier stage, or closed  no_change
    ├─ new application confirmation, confident  job created automatically (undoable)
    └─ anything uncertain ..................... suggestion for the user to confirm
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BadRequestError, NotFoundError, TooManyRequestsError
from app.db.base import utcnow
from app.models import (
    EventSource,
    InboundMessage,
    Job,
    JobEvent,
    JobStatus,
    MessageOutcome,
    MessageSource,
)
from app.schemas import InboundMessageRead, JobEventRead
from app.services.activity import change_status
from app.services.classifier import KnownJob, MessageInput, classify
from app.services.jobs import get_job
from app.services.pipeline import is_automatic_move_allowed

SNIPPET_CHARS = 400
UNKNOWN_ROLE = "Role not specified"


def _known_jobs(db: Session, user_id: int) -> list[KnownJob]:
    rows = db.execute(select(Job.id, Job.company, Job.role, Job.status).where(Job.user_id == user_id))
    return [KnownJob(id=r.id, company=r.company, role=r.role, status=r.status) for r in rows]


def _new_job(
    db: Session, user_id: int, company: str, role: str, status: JobStatus, msg: InboundMessage
) -> Job:
    job = Job(
        user_id=user_id,
        company=company[:120],
        role=(role or UNKNOWN_ROLE)[:160],
        notes=f"Added automatically from: {msg.subject or 'a message'}"[:5000],
        skills=[],
    )
    db.add(job)
    change_status(db, job, status, EventSource.message, message_id=msg.id)
    return job


def check_paste_allowed(db: Session, user_id: int) -> None:
    """Each pasted message may run the AI model for seconds, so cap how many a user sends per hour."""
    limit = get_settings().paste_max_per_hour
    recent = db.scalar(
        select(func.count())
        .select_from(InboundMessage)
        .where(
            InboundMessage.user_id == user_id,
            InboundMessage.source == MessageSource.paste,
            InboundMessage.created_at >= utcnow() - timedelta(hours=1),
        )
    )
    if (recent or 0) >= limit:
        raise TooManyRequestsError(
            f"You can paste up to {limit} messages per hour. Please try again later.", retry_after=600
        )


def find_message(db: Session, user_id: int, source: MessageSource, external_id: str) -> InboundMessage | None:
    return db.scalar(
        select(InboundMessage).where(
            InboundMessage.user_id == user_id,
            InboundMessage.source == source,
            InboundMessage.external_id == external_id,
        )
    )


def process_message(
    db: Session,
    user_id: int,
    message: MessageInput,
    *,
    source: MessageSource,
    external_id: str | None = None,
    received_at: datetime | None = None,
) -> InboundMessage:
    """Classify one message and act on it. Commits. Safe to call twice for the same Gmail message."""
    if external_id and (existing := find_message(db, user_id, source, external_id)):
        return existing

    jobs = _known_jobs(db, user_id)
    result = classify(message, jobs)
    msg = InboundMessage(
        user_id=user_id,
        source=source,
        external_id=external_id,
        sender=message.sender[:320],
        subject=message.subject[:500],
        snippet=" ".join(message.body.split())[:SNIPPET_CHARS],
        detected_status=result.status,
        detected_company=result.company[:120],
        detected_role=result.role[:160],
        confidence=round(result.confidence, 3),
        classifier=result.classifier[:80],
        reason=result.reason[:500],
        job_id=result.job_id,
        outcome=MessageOutcome.ignored,
    )
    if received_at:
        msg.received_at = received_at
    db.add(msg)

    if not result.is_job_related or result.status is None:
        if source == MessageSource.gmail:
            # Keep only the id (so it's skipped next time), not the content of unrelated personal mail.
            msg.sender = msg.subject = msg.snippet = ""
        db.commit()
        return msg

    db.flush()  # assigns msg.id, needed by the job event
    confident = result.confidence >= get_settings().auto_apply_min_confidence

    if result.job_id is not None:
        job = get_job(db, user_id, result.job_id)
        if not is_automatic_move_allowed(job.status, result.status):
            msg.outcome = MessageOutcome.no_change
        elif confident:
            change_status(db, job, result.status, EventSource.message, message_id=msg.id)
            msg.outcome = MessageOutcome.applied
        else:
            msg.outcome = MessageOutcome.suggested
    elif result.company and result.status == JobStatus.applied and confident:
        # "Thanks for applying to Acme": the user applied somewhere we don't track yet.
        job = _new_job(db, user_id, result.company, result.role, result.status, msg)
        db.flush()
        msg.job_id = job.id
        msg.outcome = MessageOutcome.created
    else:
        msg.outcome = MessageOutcome.suggested
    db.commit()
    return msg


def _get_message(db: Session, user_id: int, message_id: int) -> InboundMessage:
    msg = db.get(InboundMessage, message_id)
    if msg is None or msg.user_id != user_id:
        raise NotFoundError(f"Message {message_id} not found")
    return msg


def confirm_suggestion(
    db: Session,
    user_id: int,
    message_id: int,
    *,
    job_id: int | None = None,
    status: JobStatus | None = None,
    create_job: bool = False,
) -> InboundMessage:
    """The user accepts (or corrects) a detection. A manual decision may move a job in any direction."""
    msg = _get_message(db, user_id, message_id)
    if msg.outcome not in {MessageOutcome.suggested, MessageOutcome.no_change, MessageOutcome.ignored}:
        raise BadRequestError("This message was already handled")
    new_status = status or msg.detected_status
    if new_status is None:
        raise BadRequestError("Choose a stage for this message")

    if create_job:
        if not msg.detected_company:
            raise BadRequestError("No company was detected; pick an existing job instead")
        job = _new_job(db, user_id, msg.detected_company, msg.detected_role, new_status, msg)
    else:
        target = job_id or msg.job_id
        if target is None:
            raise BadRequestError("Pick the job this message is about, or create a new one")
        job = get_job(db, user_id, target)
        change_status(db, job, new_status, EventSource.message, message_id=msg.id)
    db.flush()
    msg.job_id = job.id
    msg.detected_status = new_status
    msg.outcome = MessageOutcome.confirmed
    db.commit()
    return msg


def dismiss_suggestion(db: Session, user_id: int, message_id: int) -> InboundMessage:
    msg = _get_message(db, user_id, message_id)
    if msg.outcome != MessageOutcome.suggested:
        raise BadRequestError("Only suggestions can be dismissed")
    msg.outcome = MessageOutcome.dismissed
    db.commit()
    return msg


def _latest_event(db: Session, job_id: int) -> JobEvent | None:
    return db.scalar(
        select(JobEvent)
        .where(JobEvent.job_id == job_id, JobEvent.undone.is_(False), JobEvent.source != EventSource.undo)
        .order_by(JobEvent.created_at.desc(), JobEvent.id.desc())
        .limit(1)
    )


def _undoable(db: Session, event: JobEvent) -> bool:
    if event.undone or event.source == EventSource.undo:
        return False
    if event.from_status is None and event.source != EventSource.message:
        return False  # the creation of a job you added yourself: delete the job instead
    latest = _latest_event(db, event.job_id)
    return latest is not None and latest.id == event.id and event.job.status == event.to_status


def undo_event(db: Session, user_id: int, event_id: int) -> Job | None:
    """Revert a status change. Returns the job, or None if undoing deleted an auto-created job."""
    event = db.get(JobEvent, event_id)
    if event is None or event.job.user_id != user_id:
        raise NotFoundError(f"Event {event_id} not found")
    if not _undoable(db, event):
        raise BadRequestError("Only the latest change of a job can be undone")

    message = db.get(InboundMessage, event.message_id) if event.message_id else None
    if message is not None:
        message.outcome = MessageOutcome.dismissed
    job = event.job
    if event.from_status is None:  # the job itself was created from a message
        if message is not None:
            message.job_id = None
        db.delete(job)
        db.commit()
        return None
    change_status(db, job, event.from_status, EventSource.undo)
    event.undone = True
    db.commit()
    db.refresh(job)
    return job


def list_messages(
    db: Session, user_id: int, *, outcomes: list[MessageOutcome] | None, limit: int, offset: int
) -> tuple[list[InboundMessageRead], int]:
    query = select(InboundMessage).where(InboundMessage.user_id == user_id)
    if outcomes:
        query = query.where(InboundMessage.outcome.in_(outcomes))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    newest_first = query.order_by(InboundMessage.received_at.desc(), InboundMessage.id.desc())
    rows = list(db.scalars(newest_first.limit(limit).offset(offset)))
    return [message_to_read(db, msg) for msg in rows], total


def message_to_read(db: Session, msg: InboundMessage) -> InboundMessageRead:
    read = InboundMessageRead.model_validate(msg)
    if msg.job_id is not None and (job := db.get(Job, msg.job_id)):
        read.job_company, read.job_role = job.company, job.role
    event = db.scalar(
        select(JobEvent).where(JobEvent.message_id == msg.id, JobEvent.undone.is_(False)).limit(1)
    )
    if event is not None and _undoable(db, event):
        read.event_id = event.id
    return read


def job_history(db: Session, user_id: int, job_id: int) -> list[JobEventRead]:
    get_job(db, user_id, job_id)  # 404 unless it's the user's job
    query = select(JobEvent).where(JobEvent.job_id == job_id)
    events = list(db.scalars(query.order_by(JobEvent.created_at.desc(), JobEvent.id.desc())))
    subjects = dict(
        db.execute(
            select(InboundMessage.id, InboundMessage.subject).where(
                InboundMessage.id.in_([e.message_id for e in events if e.message_id])
            )
        ).all()
    )
    return [
        JobEventRead.model_validate(event).model_copy(
            update={"message_subject": subjects.get(event.message_id), "can_undo": _undoable(db, event)}
        )
        for event in events
    ]
