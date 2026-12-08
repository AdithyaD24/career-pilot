"""Reusable dependencies for route functions.

`Annotated[Session, Depends(get_db)]` tells FastAPI: "before calling this
route, call get_db() and pass its result in". Dependencies can depend on
other dependencies, and FastAPI resolves the whole chain:

    route(user: CurrentUser)
      └─ get_current_user
           └─ get_auth(request, bearer, db)
                ├─ oauth2_scheme    reads "Authorization: Bearer ..." (API clients, /docs)
                ├─ the cp_access cookie (browsers)
                └─ get_db           opens a DB session

Adding `user: CurrentUser` to any route makes it require a signed-in user.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.cookies import ACCESS_COOKIE
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import csrf_token_matches, decode_access_token
from app.db.session import get_db
from app.models import User, UserSession
from app.services import sessions

DbSession = Annotated[Session, Depends(get_db)]

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# tokenUrl tells the /docs "Authorize" button where to log in.
# auto_error=False lets us fall back to the cookie and return our own 401 body.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


@dataclass
class Auth:
    user: User
    session: UserSession


def get_auth(request: Request, bearer: Annotated[str | None, Depends(oauth2_scheme)], db: DbSession) -> Auth:
    token = bearer or request.cookies.get(ACCESS_COOKIE)
    claims = decode_access_token(token) if token else None
    session = sessions.get_active(db, claims.session_id, claims.user_id) if claims else None
    user = db.get(User, claims.user_id) if session else None
    # Same message for every failure: don't tell an attacker which part was wrong.
    # A revoked session (sign-out, password change) fails here even if the token hasn't expired.
    if claims is None or session is None or user is None or not user.is_active:
        raise UnauthorizedError("Could not validate credentials")

    # Browsers send cookies automatically, even on requests another site triggers.
    # So a cookie-authenticated change must prove it came from our page (see core/security.py).
    # Bearer tokens are never sent automatically, so they need no CSRF check.
    csrf = request.headers.get(CSRF_HEADER)
    if bearer is None and request.method not in SAFE_METHODS and not csrf_token_matches(session.id, csrf):
        raise ForbiddenError("Missing or invalid CSRF token. Reload the page and try again.")
    return Auth(user=user, session=session)


CurrentAuth = Annotated[Auth, Depends(get_auth)]


def get_current_user(auth: CurrentAuth) -> User:
    return auth.user


CurrentUser = Annotated[User, Depends(get_current_user)]
