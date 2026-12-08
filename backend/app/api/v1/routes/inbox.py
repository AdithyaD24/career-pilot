"""The automatic pipeline: paste a message, review suggestions, undo automatic changes."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models import MessageOutcome, MessageSource
from app.schemas import (
    ConfirmSuggestion,
    InboundMessagePage,
    InboundMessageRead,
    JobEventRead,
    PasteMessage,
    UndoResult,
)
from app.services import inbox
from app.services.classifier import MessageInput
from app.services.jobs import to_read

router = APIRouter(tags=["automation"])


@router.post(
    "/inbox/messages",
    response_model=InboundMessageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Paste a recruiter email or message; the pipeline updates itself",
)
def paste_message(payload: PasteMessage, db: DbSession, user: CurrentUser) -> InboundMessageRead:
    inbox.check_paste_allowed(db, user.id)
    message = MessageInput(body=payload.body, subject=payload.subject, sender=payload.sender)
    msg = inbox.process_message(db, user.id, message, source=MessageSource.paste)
    return inbox.message_to_read(db, msg)


@router.get("/inbox/messages", response_model=InboundMessagePage, summary="Processed messages, newest first")
def list_messages(
    db: DbSession,
    user: CurrentUser,
    outcome: Annotated[list[MessageOutcome] | None, Query(description="e.g. ?outcome=suggested")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InboundMessagePage:
    items, total = inbox.list_messages(db, user.id, outcomes=outcome, limit=limit, offset=offset)
    return InboundMessagePage(items=items, total=total)


@router.post("/inbox/messages/{message_id}/confirm", response_model=InboundMessageRead)
def confirm(
    message_id: int, payload: ConfirmSuggestion, db: DbSession, user: CurrentUser
) -> InboundMessageRead:
    msg = inbox.confirm_suggestion(
        db, user.id, message_id, job_id=payload.job_id, status=payload.status, create_job=payload.create_job
    )
    return inbox.message_to_read(db, msg)


@router.post("/inbox/messages/{message_id}/dismiss", response_model=InboundMessageRead)
def dismiss(message_id: int, db: DbSession, user: CurrentUser) -> InboundMessageRead:
    return inbox.message_to_read(db, inbox.dismiss_suggestion(db, user.id, message_id))


@router.get("/jobs/{job_id}/events", response_model=list[JobEventRead], summary="Status history of a job")
def job_history(job_id: int, db: DbSession, user: CurrentUser) -> list[JobEventRead]:
    return inbox.job_history(db, user.id, job_id)


@router.post("/events/{event_id}/undo", response_model=UndoResult, summary="Undo the latest change of a job")
def undo(event_id: int, db: DbSession, user: CurrentUser) -> UndoResult:
    job = inbox.undo_event(db, user.id, event_id)
    return UndoResult(job=to_read(job, user.skills) if job else None)
