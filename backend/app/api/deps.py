"""Reusable dependencies for route functions.

`Annotated[Session, Depends(get_db)]` tells FastAPI: "before calling this
route, call get_db() and pass its result in". Dependencies can depend on
other dependencies, and FastAPI resolves the whole chain:

    route(user: CurrentUser)
      └─ get_current_user(token, db)
           ├─ oauth2_scheme    reads the "Authorization: Bearer ..." header
           └─ get_db           opens a DB session

Adding `user: CurrentUser` to any route makes it require a logged-in user.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.db.base import as_utc
from app.db.session import get_db
from app.models import User

DbSession = Annotated[Session, Depends(get_db)]

# tokenUrl tells the /docs "Authorize" button where to log in.
# auto_error=False lets us return our own consistent 401 body instead of FastAPI's default.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def _issued_before_password_change(user: User, issued_at: int) -> bool:
    if user.password_changed_at is None:
        return False
    return issued_at < int(as_utc(user.password_changed_at).timestamp())


def get_current_user(token: Annotated[str | None, Depends(oauth2_scheme)], db: DbSession) -> User:
    decoded = decode_access_token(token) if token else None
    user = db.get(User, decoded[0]) if decoded else None
    # Same message for every failure: don't tell an attacker which part was wrong.
    if (
        decoded is None
        or user is None
        or not user.is_active
        # A password reset signs out every session that existed before it.
        or _issued_before_password_change(user, decoded[1])
    ):
        raise UnauthorizedError("Could not validate credentials")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
