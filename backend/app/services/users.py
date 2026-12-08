"""User accounts: registration, credential checks, Google sign-in and password reset."""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BadRequestError, ConflictError, UnauthorizedError
from app.core.google import GoogleIdentity
from app.core.security import decode_email_verification_token, hash_password, verify_password
from app.db.base import as_utc, utcnow
from app.models import PasswordResetToken, User
from app.schemas import ChangePassword, DeleteAccount, ProfileUpdate, UserCreate
from app.services import mail, sessions

RESET_EMAIL_COOLDOWN = timedelta(minutes=1)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def create_user(db: Session, payload: UserCreate) -> User:
    if get_by_email(db, payload.email):
        raise ConflictError("An account with this email already exists")
    user = User(
        email=normalize_email(payload.email),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        timezone=payload.timezone,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Two sign-ups with the same email at the same moment: the unique index catches the loser.
        db.rollback()
        raise ConflictError("An account with this email already exists") from None
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    """Return the user if the email and password match an active account."""
    user = get_by_email(db, email)
    if not verify_password(password, user.hashed_password if user else None):
        return None
    if user is None or not user.is_active:
        return None
    return user


def login_with_google(db: Session, identity: GoogleIdentity) -> User:
    """Find or create the user for a verified Google identity.

    1. Known Google account (by `sub`)       -> that user.
    2. Email matches an existing account     -> link Google to it. Google has verified
       this person owns the email.
    3. Otherwise                             -> new account with no password.

    Pre-account takeover: password sign-up doesn't verify email, so an attacker could
    register victim@gmail.com first and wait. If the existing account's email was never
    verified, Google has just proven the real owner is here, so we remove that unproven
    password and sign out its sessions before linking. The owner can set a new password
    later with "Forgot password".
    """
    if not identity.email_verified:
        raise UnauthorizedError("Your Google email address is not verified")

    user = db.scalar(select(User).where(User.google_sub == identity.sub))
    if user is None:
        user = get_by_email(db, identity.email)
        if user is None:
            user = User(
                email=normalize_email(identity.email),
                full_name=(identity.name or identity.email.split("@")[0])[:120],
                hashed_password=None,
            )
            db.add(user)
        elif user.google_sub is not None:
            # The email belongs to an account linked to a DIFFERENT Google account.
            raise ConflictError("This email is already linked to another Google account")
        elif not user.email_verified:
            user.hashed_password = None
            user.password_changed_at = utcnow()
            sessions.revoke_all(db, user.id)  # sign out whoever set that password
        user.google_sub = identity.sub
        user.email_verified = True
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise ConflictError("This account changed at the same time; please try again") from None
        db.refresh(user)

    if not user.is_active:
        raise UnauthorizedError("This account is disabled")
    return user


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def create_password_reset(db: Session, email: str) -> tuple[User, str] | None:
    """Create a one-time reset token. Returns (user, raw token), or None if no email should be sent.

    The caller must respond the same way either way, so the endpoint can't be used
    to discover which emails have accounts.
    """
    user = get_by_email(db, email)
    if user is None or not user.is_active:
        return None

    now = utcnow()
    # Cooldown: at most one reset email per minute per account, to stop email flooding.
    recent = db.scalar(
        select(PasswordResetToken.id).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.created_at >= now - RESET_EMAIL_COOLDOWN,
        )
    )
    if recent is not None:
        return None

    # Housekeeping: drop this user's used or expired tokens.
    db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            or_(PasswordResetToken.used_at.is_not(None), PasswordResetToken.expires_at < now),
        )
    )
    raw_token = secrets.token_urlsafe(32)  # 256 bits of randomness: unguessable
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_reset_token(raw_token),
            expires_at=now + timedelta(minutes=get_settings().password_reset_expire_minutes),
        )
    )
    db.commit()
    return user, raw_token


def reset_password(db: Session, raw_token: str, new_password: str) -> User:
    now = utcnow()
    token_hash = _hash_reset_token(raw_token)
    token = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash))
    user = db.get(User, token.user_id) if token else None
    if (
        token is None
        or user is None
        or not user.is_active
        or token.used_at is not None
        or as_utc(token.expires_at) < now
    ):
        raise BadRequestError("This reset link is invalid or has expired. Please request a new one.")

    user.hashed_password = hash_password(new_password)
    user.password_changed_at = now
    sessions.revoke_all(db, user.id)  # sign out every device: whoever knew the old password is out
    user.email_verified = True  # they received the link, so they own the address
    # Burn this token and any other outstanding ones for the user.
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    db.commit()
    return user


def update_profile(db: Session, user: User, payload: ProfileUpdate) -> User:
    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


def change_password(db: Session, user: User, payload: ChangePassword, *, keep_session_id: int) -> User:
    """Set a new password. Requires the current one if there is one. Signs out the user's other sessions."""
    if user.has_password and not verify_password(payload.current_password or "", user.hashed_password):
        raise BadRequestError("Your current password is incorrect")
    user.hashed_password = hash_password(payload.new_password)
    user.password_changed_at = utcnow()
    db.commit()
    sessions.revoke_all(db, user.id, except_session_id=keep_session_id)
    db.refresh(user)
    return user


def verify_email(db: Session, raw_token: str) -> User:
    decoded = decode_email_verification_token(raw_token)
    user = db.get(User, decoded[0]) if decoded else None
    # The link names the address it was sent to: after an email change, old links stop working.
    if decoded is None or user is None or user.email != decoded[1]:
        raise BadRequestError("This verification link is invalid or has expired. Request a new one.")
    if not user.email_verified:
        user.email_verified = True
        db.commit()
    return user


def delete_account(db: Session, user: User, payload: DeleteAccount) -> None:
    """Delete the user and everything they own (jobs, messages, sessions; mailbox access is revoked)."""
    if user.has_password and not verify_password(payload.password or "", user.hashed_password):
        raise BadRequestError("Your password is incorrect")
    mail.disconnect_all(db, user.id)  # revoke at the provider too, not just forget the token
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.delete(user)  # jobs, messages, events and sessions go with it (ON DELETE CASCADE)
    db.commit()
