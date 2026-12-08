"""Reading and saving a user's mailbox connections."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.models import MailConnection, MailProvider


def get_connection(db: Session, user_id: int, provider: MailProvider) -> MailConnection | None:
    return db.scalar(
        select(MailConnection).where(MailConnection.user_id == user_id, MailConnection.provider == provider)
    )


def list_connections(db: Session, user_id: int) -> list[MailConnection]:
    return list(db.scalars(select(MailConnection).where(MailConnection.user_id == user_id)))


def save_connection(
    db: Session,
    user_id: int,
    provider: MailProvider,
    *,
    account_email: str,
    secret: str,
    settings: dict | None = None,
) -> MailConnection:
    """Create the connection, or replace the credentials of an existing one (a reconnect)."""
    connection = get_connection(db, user_id, provider) or MailConnection(user_id=user_id, provider=provider)
    connection.account_email = account_email[:320]
    connection.encrypted_secret = encrypt(secret)
    connection.settings = settings or {}
    connection.last_error = ""
    db.add(connection)
    db.commit()
    return connection
