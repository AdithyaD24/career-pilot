"""Sessions: how a browser stays signed in, and how it gets signed out.

    login ──► session row + refresh token (httpOnly cookie, path /api/v1/auth)
                         + access token  (httpOnly cookie, 15 minutes)
    access token expires ──► POST /auth/refresh with the refresh cookie
                         ──► new access token AND a new refresh token (rotation)

Rotation: each refresh token works once. If an old one shows up again, someone
copied it, so the whole session is revoked and both the thief and the user must
sign in again. One exception: two tabs refreshing at the same moment both send
the same token; a repeat within REUSE_GRACE gets a new access token but no
new refresh token (the browser already holds the newest one).

The session ends after `refresh_token_idle_days` without use, or after
`session_max_days` in total, whichever comes first.
"""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import UnauthorizedError
from app.db.base import as_utc, utcnow
from app.models import User, UserSession

logger = logging.getLogger(__name__)

REUSE_GRACE = timedelta(seconds=30)
SESSION_ENDED = "Your session has ended. Please sign in again."


@dataclass
class Renewal:
    session: UserSession
    user: User
    refresh_token: str | None  # None: keep the refresh cookie the browser already has


def _hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def _expiry(session: UserSession):
    settings = get_settings()
    idle_end = utcnow() + timedelta(days=settings.refresh_token_idle_days)
    hard_end = as_utc(session.created_at) + timedelta(days=settings.session_max_days)
    return min(idle_end, hard_end)


def is_active(session: UserSession | None) -> bool:
    return session is not None and session.revoked_at is None and as_utc(session.expires_at) > utcnow()


def start_session(
    db: Session, user: User, *, user_agent: str = "", ip_address: str = ""
) -> tuple[UserSession, str]:
    """Create a session for a user who just proved who they are. Returns (session, raw refresh token)."""
    raw = secrets.token_urlsafe(32)
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=_hash(raw),
        user_agent=user_agent[:300],
        ip_address=ip_address[:45],
        created_at=utcnow(),
    )
    session.expires_at = _expiry(session)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, raw


def refresh(db: Session, raw_token: str | None) -> Renewal:
    """Swap a refresh token for a new one. Raises UnauthorizedError if the session is over."""
    if not raw_token:
        raise UnauthorizedError(SESSION_ENDED)
    token_hash = _hash(raw_token)
    now = utcnow()

    session = db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
    rotate = True
    if session is None:
        session = db.scalar(select(UserSession).where(UserSession.previous_token_hash == token_hash))
        if session is None:
            raise UnauthorizedError(SESSION_ENDED)
        if session.rotated_at is not None and now - as_utc(session.rotated_at) <= REUSE_GRACE:
            rotate = False  # second tab, same moment
        else:
            # An old token came back: it was copied. End the session for everyone holding it.
            logger.warning("Refresh token reuse detected; revoking session %s", session.id)
            session.revoked_at = session.revoked_at or now
            db.commit()
            raise UnauthorizedError(SESSION_ENDED)

    user = db.get(User, session.user_id)
    if not is_active(session) or user is None or not user.is_active:
        raise UnauthorizedError(SESSION_ENDED)

    new_raw = None
    if rotate:
        new_raw = secrets.token_urlsafe(32)
        session.previous_token_hash = session.refresh_token_hash
        session.refresh_token_hash = _hash(new_raw)
        session.rotated_at = now
        session.expires_at = _expiry(session)  # sliding idle window, capped by session_max_days
    session.last_used_at = now
    db.commit()
    return Renewal(session=session, user=user, refresh_token=new_raw)


def get_active(db: Session, session_id: int, user_id: int) -> UserSession | None:
    session = db.get(UserSession, session_id)
    return session if is_active(session) and session.user_id == user_id else None


def find_by_refresh_token(db: Session, raw_token: str | None) -> UserSession | None:
    if not raw_token:
        return None
    return db.scalar(select(UserSession).where(UserSession.refresh_token_hash == _hash(raw_token)))


def revoke(db: Session, session: UserSession) -> None:
    session.revoked_at = session.revoked_at or utcnow()
    db.commit()


def revoke_all(db: Session, user_id: int, *, except_session_id: int | None = None) -> int:
    """Sign the user out everywhere (optionally except the current session). Returns how many ended."""
    query = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_session_id is not None:
        query = query.where(UserSession.id != except_session_id)
    count = db.execute(query.values(revoked_at=utcnow())).rowcount
    db.commit()
    return count


def list_active(db: Session, user_id: int) -> list[UserSession]:
    rows = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.last_used_at.desc())
    )
    return [session for session in rows if is_active(session)]
