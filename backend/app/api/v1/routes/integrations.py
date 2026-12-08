"""Mailbox connections (Gmail, Outlook, IMAP). Syncs run in the background (BackgroundTasks or the worker)."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.db.session import get_session_factory
from app.models import MailConnection, MailProvider
from app.schemas import (
    GmailConnect,
    ImapConnect,
    IntegrationsStatus,
    MailboxStatus,
    OutlookAuthorization,
    OutlookConnect,
)
from app.services import mail, rate_limit
from app.services.mail import gmail, imap, outlook

router = APIRouter(prefix="/integrations", tags=["automation"])

SessionFactory = Annotated[sessionmaker[Session], Depends(get_session_factory)]
# Each attempt makes us sign in to a mail server with what the user typed; don't be a password-guessing relay.
IMAP_CONNECT_LIMIT = rate_limit.Limit(10, timedelta(hours=1))


def _mailbox(
    provider: MailProvider, connection: MailConnection | None, *, syncing: bool = False
) -> MailboxStatus:
    module = mail.PROVIDERS[provider]
    base = {"provider": provider, "label": module.LABEL, "available": module.is_configured()}
    if connection is None:
        return MailboxStatus(connected=False, **base)
    return MailboxStatus(
        connected=True,
        account_email=connection.account_email,
        host=connection.settings.get("host") if provider == MailProvider.imap else None,
        last_synced_at=connection.last_synced_at,
        last_error=connection.last_error,
        messages_processed=connection.messages_processed,
        syncing=syncing or connection.sync_started_at is not None,
        **base,
    )


def _status(db: Session, user_id: int, *, syncing: MailProvider | None = None) -> IntegrationsStatus:
    settings = get_settings()
    connections = {c.provider: c for c in mail.list_connections(db, user_id)}
    return IntegrationsStatus(
        mailboxes=[
            _mailbox(provider, connections.get(provider), syncing=provider == syncing)
            for provider in MailProvider
        ],
        ai_enabled=bool(settings.ollama_url),
        ai_model=settings.ollama_model if settings.ollama_url else None,
    )


@router.get("", response_model=IntegrationsStatus, summary="Connected mailboxes and the classifier in use")
def get_status(db: DbSession, user: CurrentUser) -> IntegrationsStatus:
    return _status(db, user.id)


@router.post(
    "/gmail/connect",
    response_model=IntegrationsStatus,
    summary="Connect Gmail with a Google authorization code",
)
def connect_gmail(
    payload: GmailConnect, db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> IntegrationsStatus:
    gmail.connect(db, user.id, payload.code)
    tasks.add_task(
        mail.sync_user, factory, user.id, MailProvider.gmail
    )  # first sync right after the response
    return _status(db, user.id, syncing=MailProvider.gmail)


@router.get(
    "/outlook/authorize",
    response_model=OutlookAuthorization,
    summary="Start connecting Outlook: Microsoft's sign-in URL",
)
def authorize_outlook(user: CurrentUser) -> OutlookAuthorization:
    url, verifier = outlook.authorization_url(user.id)
    return OutlookAuthorization(url=url, code_verifier=verifier)


@router.post("/outlook/connect", response_model=IntegrationsStatus, summary="Finish connecting Outlook")
def connect_outlook(
    payload: OutlookConnect, db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> IntegrationsStatus:
    outlook.connect(db, user.id, payload.code, payload.state, payload.code_verifier)
    tasks.add_task(mail.sync_user, factory, user.id, MailProvider.outlook)
    return _status(db, user.id, syncing=MailProvider.outlook)


@router.post(
    "/imap/connect", response_model=IntegrationsStatus, summary="Connect any mailbox with an app password"
)
def connect_imap(
    payload: ImapConnect, db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> IntegrationsStatus:
    if not imap.is_configured():
        raise ServiceUnavailableError("IMAP sync is turned off on this server")
    rate_limit.hit(
        db, f"imap-connect:{user.id}", IMAP_CONNECT_LIMIT, "Too many connection attempts. Try again later."
    )
    imap.connect(db, user.id, str(payload.email), payload.password, payload.host, payload.username)
    tasks.add_task(mail.sync_user, factory, user.id, MailProvider.imap)
    return _status(db, user.id, syncing=MailProvider.imap)


@router.post("/{provider}/sync", response_model=IntegrationsStatus, status_code=status.HTTP_202_ACCEPTED)
def sync_now(
    provider: MailProvider, db: DbSession, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory
) -> IntegrationsStatus:
    if mail.get_connection(db, user.id, provider) is None:
        raise BadRequestError(f"Connect {mail.PROVIDERS[provider].LABEL} first")
    tasks.add_task(mail.sync_user, factory, user.id, provider)
    return _status(db, user.id, syncing=provider)


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT, summary="Disconnect a mailbox")
def disconnect(provider: MailProvider, db: DbSession, user: CurrentUser) -> None:
    mail.disconnect(db, user.id, provider)
