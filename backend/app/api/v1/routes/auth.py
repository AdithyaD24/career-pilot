"""Sign up, log in (password or Google), password reset, and "who am I"."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.email import send_email
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.core.google import verify_google_id_token
from app.core.security import create_access_token
from app.models import User
from app.schemas import (
    ForgotPasswordRequest,
    GoogleLogin,
    Message,
    ResetPasswordRequest,
    Token,
    UserCreate,
    UserRead,
)
from app.services import login_throttle
from app.services import users as user_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_token(user: User) -> Token:
    return Token(
        access_token=create_access_token(user.id),
        expires_in=get_settings().access_token_expire_minutes * 60,
    )


@router.post(
    "/register",
    response_model=Token,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
def register(payload: UserCreate, db: DbSession) -> Token:
    """Create an account and return a token, so the user is logged in straight away."""
    return _issue_token(user_service.create_user(db, payload))


@router.post(
    "/login",
    response_model=Token,
    responses={
        401: {"description": "Wrong email or password"},
        429: {"description": "Too many failed attempts; see the Retry-After header"},
    },
)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: DbSession) -> Token:
    """OAuth2 password flow. The body is a FORM (not JSON) with `username` and `password` fields.

    The spec calls the field `username`; we put the email in it. Using the standard
    shape is what makes the "Authorize" button in /docs work.
    """
    email = user_service.normalize_email(form.username)
    # Behind a proxy this is the real client IP only if uvicorn trusts that proxy
    # (FORWARDED_ALLOW_IPS); otherwise clients could fake X-Forwarded-For.
    ip_address = request.client.host if request.client else "unknown"

    # Check BEFORE verifying the password, so a locked-out guesser learns nothing.
    login_throttle.check_allowed(db, email, ip_address)
    user = user_service.authenticate(db, email, form.password)
    if user is None:
        login_throttle.record_failure(db, email, ip_address)
        raise UnauthorizedError("Incorrect email or password")
    login_throttle.clear_failures(db, email)
    return _issue_token(user)


@router.post(
    "/google",
    response_model=Token,
    responses={
        401: {"description": "Invalid Google credential"},
        503: {"description": "Google sign-in not configured or unavailable"},
    },
)
def google_login(payload: GoogleLogin, db: DbSession) -> Token:
    """Exchange a Google ID token (from the "Sign in with Google" button) for our own token.

    Works for both sign-up and sign-in: the account is created on first use.
    """
    client_id = get_settings().google_client_id
    if not client_id:
        raise ServiceUnavailableError("Google sign-in is not enabled on this server")
    identity = verify_google_id_token(payload.credential, client_id)
    return _issue_token(user_service.login_with_google(db, identity))


RESET_REQUESTED_MESSAGE = "If an account exists for that email, we've sent a link to reset the password."


def _send_reset_email(to: str, full_name: str, raw_token: str) -> None:
    settings = get_settings()
    link = f"{settings.frontend_url}/reset-password?{urlencode({'token': raw_token})}"
    send_email(
        to=to,
        subject="Reset your CareerPilot password",
        body=(
            f"Hi {full_name},\n\n"
            f"Use this link to choose a new password. It expires in "
            f"{settings.password_reset_expire_minutes} minutes and works once:\n\n{link}\n\n"
            "If you didn't ask for this, ignore this email; your password won't change.\n"
        ),
    )


@router.post("/forgot-password", response_model=Message, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(payload: ForgotPasswordRequest, background: BackgroundTasks, db: DbSession) -> Message:
    """Email a reset link. Always answers the same way, so it can't reveal which emails have accounts.

    The email is sent by a BackgroundTask: FastAPI returns the response first and
    sends afterwards, so the response time doesn't depend on whether we sent one.
    """
    result = user_service.create_password_reset(db, payload.email)
    if result is not None:
        user, raw_token = result
        background.add_task(_send_reset_email, user.email, user.full_name, raw_token)
    return Message(detail=RESET_REQUESTED_MESSAGE)


@router.post(
    "/reset-password",
    response_model=Message,
    responses={400: {"description": "Invalid, used or expired reset link"}},
)
def reset_password(payload: ResetPasswordRequest, db: DbSession) -> Message:
    """Set a new password using the token from the email. Signs the user out everywhere."""
    user = user_service.reset_password(db, payload.token, payload.password)
    login_throttle.clear_failures(db, user.email)
    return Message(detail="Your password has been updated. You can now sign in.")


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser) -> User:
    return user
