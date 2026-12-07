"""Gmail connection. The sync itself runs in the background (BackgroundTasks or the worker)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import BadRequestError
from app.db.session import get_session_factory
from app.models import GmailConnection
from app.schemas import GmailConnect, GmailStatus
from app.services import gmail

router = APIRouter(prefix="/integrations/gmail", tags=["automation"])

SessionFactory = Annotated[sessionmaker[Session], Depends(get_session_factory)]


def _status(connection: GmailConnection | None, *, syncing: bool = False) -> GmailStatus:
    settings = get_settings()
    base = {
        "available": gmail.is_configured(),
        "ai_enabled": bool(settings.ollama_url),
        "ai_model": settings.ollama_model if settings.ollama_url else None,
    }
    if connection is None:
        return GmailStatus(connected=False, **base)
    return GmailStatus(
        connected=True,
        google_email=connection.google_email,
        last_synced_at=connection.last_synced_at,
        last_error=connection.last_error,
        messages_processed=connection.messages_processed,
        syncing=syncing or connection.sync_started_at is not None,
        **base,
    )


@router.get("", response_model=GmailStatus)
def get_status(db: DbSession, user: CurrentUser) -> GmailStatus:
    return _status(gmail.get_connection(db, user.id))


@router.post("/connect", response_model=GmailStatus, summary="Connect Gmail with a Google authorization code")
def connect(
    payload: GmailConnect, db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> GmailStatus:
    connection = gmail.connect(db, user.id, payload.code)
    tasks.add_task(gmail.sync_user, factory, user.id)  # first sync right away, after the response
    return _status(connection, syncing=True)


@router.post("/sync", response_model=GmailStatus, status_code=status.HTTP_202_ACCEPTED)
def sync_now(
    db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> GmailStatus:
    connection = gmail.get_connection(db, user.id)
    if connection is None:
        raise BadRequestError("Connect Gmail first")
    tasks.add_task(gmail.sync_user, factory, user.id)
    return _status(connection, syncing=True)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, summary="Disconnect Gmail and revoke access")
def disconnect(db: DbSession, user: CurrentUser) -> None:
    gmail.disconnect(db, user.id)
