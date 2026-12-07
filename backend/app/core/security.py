"""Password hashing and JWT access tokens.

Passwords: never store them. Store an Argon2 hash; to log in, hash the
attempt and compare. pwdlib handles salting and constant-time comparison.

Tokens: after login the client receives a signed JWT and sends it back on
every request as `Authorization: Bearer <token>`. The server verifies the
signature with SECRET_KEY, so it needs no session storage. The token is
signed, NOT encrypted: anyone can read its claims, so never put secrets in it.
"""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hash = PasswordHash.recommended()  # Argon2id

# Verifying against a dummy hash when the email doesn't exist makes a failed login
# take the same time either way, so attackers can't probe which emails are registered.
_DUMMY_HASH = password_hash.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    if hashed is None:
        password_hash.verify(password, _DUMMY_HASH)
        return False
    return password_hash.verify(password, hashed)


def create_access_token(user_id: int) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),  # subject: who the token belongs to
        "iat": now,  # issued at
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),  # expiry
    }
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> tuple[int, int] | None:
    """Return (user_id, issued_at_unix_seconds) if the token is valid and unexpired, else None."""
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            # Pin the algorithm: never let the token choose how it is verified.
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        return int(claims["sub"]), int(claims["iat"])
    except (jwt.InvalidTokenError, ValueError):
        return None
