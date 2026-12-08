"""Mail sync: read recruiter emails from the user's mailboxes and feed them to the pipeline.

Providers (one module each, same functions; see base.Provider):
- gmail:   Google OAuth + Gmail API
- outlook: Microsoft OAuth + Microsoft Graph
- imap:    any other provider, with an app password

A sync (button, or the worker every few minutes) asks the provider for new
job-related messages and passes each to inbox.process_message. Message ids are
remembered, so nothing is read twice. Unrelated emails leave nothing but their id.
"""

import logging
from collections.abc import Callable
from datetime import timedelta
from types import ModuleType

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import http
from app.core.config import get_settings
from app.db.base import as_utc, utcnow
from app.models import MailConnection, MailProvider, MessageSource
from app.services import inbox
from app.services.mail import gmail, imap, outlook
from app.services.mail.base import MailAuthError, MailUnavailableError
from app.services.mail.store import get_connection, list_connections

logger = logging.getLogger(__name__)

__all__ = ["PROVIDERS", "disconnect", "disconnect_all", "get_connection", "list_connections", "sync_all"]

PROVIDERS: dict[MailProvider, ModuleType] = {
    MailProvider.gmail: gmail,
    MailProvider.outlook: outlook,
    MailProvider.imap: imap,
}
STALE_SYNC = timedelta(minutes=10)  # a sync "running" longer than this is assumed to have crashed


def is_configured(provider: MailProvider) -> bool:
    return PROVIDERS[provider].is_configured()


def disconnect(db: Session, user_id: int, provider: MailProvider) -> None:
    connection = get_connection(db, user_id, provider)
    if connection is None:
        return
    PROVIDERS[provider].revoke(connection)
    db.delete(connection)
    db.commit()


def disconnect_all(db: Session, user_id: int) -> None:
    for connection in list_connections(db, user_id):
        disconnect(db, user_id, connection.provider)


def _claim(db: Session, connection: MailConnection) -> bool:
    """Mark the connection as syncing, unless another sync is already running."""
    now = utcnow()
    started = MailConnection.sync_started_at
    claimed = db.execute(
        update(MailConnection)
        .where(MailConnection.id == connection.id, started.is_(None) | (started < now - STALE_SYNC))
        .values(sync_started_at=now)
    ).rowcount
    db.commit()
    db.refresh(connection)
    return claimed == 1


def _seen_check(db: Session, connection: MailConnection) -> Callable[[str], bool]:
    """A function telling whether a provider message id was already processed for this mailbox."""
    source = MessageSource(connection.provider.value)

    def seen(external_id: str) -> bool:
        return inbox.find_message(db, connection.user_id, source, external_id) is not None

    return seen


def sync_connection(db: Session, connection: MailConnection) -> int:
    """Fetch and process new emails. Returns how many were processed."""
    if not _claim(db, connection):
        return 0
    settings = get_settings()
    provider = PROVIDERS[connection.provider]
    source = MessageSource(connection.provider.value)
    processed = 0
    try:
        if connection.last_synced_at:
            since = as_utc(connection.last_synced_at) - timedelta(days=1)  # overlap; ids dedupe
        else:
            since = utcnow() - timedelta(days=settings.mail_initial_lookback_days)
        fetched = provider.fetch(
            connection,
            since=since,
            limit=settings.mail_max_messages_per_sync,
            seen=_seen_check(db, connection),
        )
        # Oldest first, so "applied" is seen before "interview" before "offer".
        for item in sorted(fetched, key=lambda item: item.received_at):
            try:
                inbox.process_message(
                    db,
                    connection.user_id,
                    item.message,
                    source=source,
                    external_id=item.external_id,
                    received_at=item.received_at,
                )
                processed += 1
            except IntegrityError:
                db.rollback()  # processed concurrently by another sync

        connection.last_synced_at = utcnow()
        connection.last_error = ""
        connection.messages_processed += processed
    except MailAuthError as exc:
        connection.last_error = f"{exc}. Please reconnect {provider.LABEL}."
    except (MailUnavailableError, http.HttpError, OSError) as exc:
        logger.warning("%s sync failed for user %s: %s", provider.LABEL, connection.user_id, exc)
        connection.last_error = f"Could not reach {provider.LABEL}. Will retry on the next sync."
    finally:
        connection.sync_started_at = None
        db.commit()
    return processed


def sync_user(session_factory: Callable[[], Session], user_id: int, provider: MailProvider) -> None:
    """Entry point for background tasks: uses its own session (the request's one is closed by then)."""
    with session_factory() as db:
        connection = get_connection(db, user_id, provider)
        if connection is not None:
            sync_connection(db, connection)


def sync_all(session_factory: Callable[[], Session]) -> int:
    """Sync every connected mailbox whose provider is configured. Used by the worker."""
    with session_factory() as db:
        targets = list(db.execute(select(MailConnection.user_id, MailConnection.provider)).tuples())
    total = 0
    for user_id, provider in targets:
        if not is_configured(provider):
            continue
        with session_factory() as db:
            connection = get_connection(db, user_id, provider)
            if connection is not None:
                total += sync_connection(db, connection)
    return total
