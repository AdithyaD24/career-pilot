"""A person who can log in. Owns their jobs."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored lower-cased (see services/users.py), so the unique index is case-insensitive in practice.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    # None for accounts created with Google that never set a password.
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # True once ownership of the email is proven (Google sign-in, or a password reset link).
    # Password sign-ups start unverified; see services/users.login_with_google for why it matters.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Google's stable account id (the ID token's "sub"). Emails can change; this can't.
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    # Access tokens issued before this moment are rejected, so a password reset
    # signs the user out everywhere (see api/deps.py).
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Deactivate instead of deleting: a disabled user's tokens stop working immediately.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def has_password(self) -> bool:
        return self.hashed_password is not None

    @property
    def google_linked(self) -> bool:
        return self.google_sub is not None
