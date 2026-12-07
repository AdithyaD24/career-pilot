"""Verify "Sign in with Google" ID tokens.

The browser gets an ID token (a JWT) from Google and sends it to us. Unlike our
own tokens (HS256, one shared secret), Google signs with RS256: a private key only
Google has. We verify with Google's PUBLIC keys, fetched from its JWKS endpoint
and cached. The checks below are what make the token trustworthy:

- signature: really issued by Google
- aud:       issued for OUR app (GOOGLE_CLIENT_ID), not some other site
- iss:       from accounts.google.com
- exp:       not expired
"""

import logging
from dataclasses import dataclass

import jwt
from jwt import PyJWKClient

from app.core.errors import ServiceUnavailableError, UnauthorizedError

logger = logging.getLogger(__name__)

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}

_jwks_client = PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, lifespan=3600, timeout=10)


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str  # Google's permanent account id
    email: str
    email_verified: bool
    name: str | None


def _signing_key(token: str) -> object:
    """Look up the public key matching the token's `kid` header. Tests replace this."""
    return _jwks_client.get_signing_key_from_jwt(token).key


def verify_google_id_token(token: str, client_id: str) -> GoogleIdentity:
    try:
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=["RS256"],
            audience=client_id,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "email"]},
        )
    except jwt.PyJWKClientConnectionError:
        logger.exception("Could not fetch Google signing keys")
        raise ServiceUnavailableError("Google sign-in is temporarily unavailable") from None
    except jwt.PyJWTError as exc:
        logger.info("Rejected Google ID token: %s", exc)
        raise UnauthorizedError("Invalid Google credential") from None

    if claims["iss"] not in GOOGLE_ISSUERS:
        raise UnauthorizedError("Invalid Google credential")

    return GoogleIdentity(
        sub=str(claims["sub"]),
        email=str(claims["email"]),
        email_verified=bool(claims.get("email_verified", False)),
        name=claims.get("name"),
    )
