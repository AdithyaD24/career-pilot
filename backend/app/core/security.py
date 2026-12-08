"""Password hashing and JWT access tokens.

Passwords: never store them. Store an Argon2 hash; to log in, hash the
attempt and compare. pwdlib handles salting and constant-time comparison.

Access tokens: a short-lived signed JWT naming the user and their session
(`sid`). Browsers get it in an httpOnly cookie; API clients may send it as
`Authorization: Bearer <token>`. It is signed, NOT encrypted: anyone can read
its claims, so never put secrets in it. Sessions and refresh tokens live in
app/services/sessions.py.
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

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


class AccessClaims(NamedTuple):
    user_id: int
    session_id: int


def _secret() -> str:
    return get_settings().secret_key.get_secret_value()


def create_access_token(user_id: int, session_id: int) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),  # subject: who the token belongs to
        "sid": session_id,  # which session; revoking the session kills the token at once
        "typ": "access",
        "iat": now,  # issued at
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),  # expiry
    }
    return jwt.encode(claims, _secret(), algorithm=settings.jwt_algorithm)


def _decode(token: str, purpose: str, required: list[str]) -> dict | None:
    try:
        claims = jwt.decode(
            token,
            _secret(),
            # Pin the algorithm: never let the token choose how it is verified.
            algorithms=[get_settings().jwt_algorithm],
            options={"require": ["sub", "exp", "typ", *required]},
        )
    except jwt.InvalidTokenError:
        return None
    # A token made for one purpose (e.g. email verification) must never work as another.
    return claims if claims.get("typ") == purpose else None


def decode_access_token(token: str) -> AccessClaims | None:
    """Return who the token belongs to if it is valid and unexpired, else None."""
    claims = _decode(token, "access", ["sid", "iat"])
    try:
        return AccessClaims(int(claims["sub"]), int(claims["sid"])) if claims else None
    except (TypeError, ValueError):
        return None


def csrf_token_for(session_id: int) -> str:
    """CSRF token for a session: an HMAC only the server can compute.

    Cookies are sent automatically, so a cookie-authenticated request that changes
    something must also carry this value in the X-CSRF-Token header. Another site can
    make the browser send our cookies, but it can't read this value, so it can't forge
    the header.
    """
    message = f"csrf:{session_id}".encode()
    return hmac.new(_secret().encode(), message, hashlib.sha256).hexdigest()


def csrf_token_matches(session_id: int, candidate: str | None) -> bool:
    return bool(candidate) and hmac.compare_digest(csrf_token_for(session_id), candidate)


def create_email_verification_token(user_id: int, email: str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "email": email,  # changing the email invalidates old links
        "typ": "verify_email",
        "iat": now,
        "exp": now + timedelta(hours=settings.email_verification_expire_hours),
    }
    return jwt.encode(claims, _secret(), algorithm=settings.jwt_algorithm)


def decode_email_verification_token(token: str) -> tuple[int, str] | None:
    claims = _decode(token, "verify_email", ["email"])
    try:
        return (int(claims["sub"]), str(claims["email"])) if claims else None
    except (TypeError, ValueError):
        return None


def create_oauth_state(user_id: int, provider: str) -> str:
    """The OAuth `state` for connecting a mailbox: says who started the flow, expires in 10 minutes.

    Checked when the code comes back, so a code can't be attached to another account
    (e.g. an attacker tricking a signed-in victim into connecting the attacker's mailbox).
    """
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "provider": provider,
        "nonce": secrets.token_urlsafe(8),
        "typ": "oauth_state",
        "iat": now,
        "exp": now + timedelta(minutes=10),
    }
    return jwt.encode(claims, _secret(), algorithm=get_settings().jwt_algorithm)


def oauth_state_matches(token: str, user_id: int, provider: str) -> bool:
    claims = _decode(token, "oauth_state", ["provider"])
    return bool(claims) and claims["sub"] == str(user_id) and claims["provider"] == provider
