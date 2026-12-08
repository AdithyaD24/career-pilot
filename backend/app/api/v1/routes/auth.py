"""Sign up, sign in (password or Google), sessions, account settings and password reset.

Every sign-in creates a *session* (see services/sessions.py) and sets two httpOnly
cookies: a 15-minute access token and a refresh token. The browser renews the
access token with POST /auth/refresh. The JSON body also carries the access token,
so API clients and the /docs "Authorize" button can use `Authorization: Bearer`.
"""

from datetime import timedelta
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, File, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentAuth, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.cookies import ACCESS_COOKIE, REFRESH_COOKIE, clear_session_cookies, set_session_cookies
from app.core.email import send_email
from app.core.errors import BadRequestError, NotFoundError, ServiceUnavailableError, UnauthorizedError
from app.core.google import verify_google_id_token
from app.core.security import (
    create_access_token,
    create_email_verification_token,
    csrf_token_for,
    decode_access_token,
)
from app.models import User, UserSession
from app.schemas import (
    ChangePassword,
    DeleteAccount,
    ForgotPasswordRequest,
    GoogleLogin,
    Message,
    ProfileUpdate,
    ResetPasswordRequest,
    ResumeRead,
    ResumeUpdate,
    SessionRead,
    SessionResponse,
    UserCreate,
    UserRead,
    VerifyEmail,
)
from app.services import login_throttle, rate_limit, resume, sessions
from app.services import users as user_service

router = APIRouter(prefix="/auth", tags=["auth"])

# Confirmation emails per account: one a minute, five a day (stops using us to flood an inbox).
RESEND_LIMITS = [rate_limit.Limit(1, timedelta(minutes=1)), rate_limit.Limit(5, timedelta(days=1))]

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _client_ip(request: Request) -> str:
    # Behind a proxy this is the real client IP only if uvicorn trusts that proxy
    # (FORWARDED_ALLOW_IPS); otherwise clients could fake X-Forwarded-For.
    return request.client.host if request.client else "unknown"


def _session_response(
    response: Response, user: User, session: UserSession, refresh_token: str | None
) -> SessionResponse:
    access_token = create_access_token(user.id, session.id)
    set_session_cookies(response, access_token, refresh_token, session.expires_at)
    return SessionResponse(
        access_token=access_token,
        expires_in=get_settings().access_token_expire_minutes * 60,
        csrf_token=csrf_token_for(session.id),
        session_expires_at=session.expires_at,
        user=UserRead.model_validate(user),
    )


def _sign_in(request: Request, response: Response, db: DbSession, user: User) -> SessionResponse:
    session, refresh_token = sessions.start_session(
        db, user, user_agent=request.headers.get("user-agent", ""), ip_address=_client_ip(request)
    )
    return _session_response(response, user, session, refresh_token)


def _send_verification_email(to: str, full_name: str, user_id: int) -> None:
    settings = get_settings()
    token = create_email_verification_token(user_id, to)
    link = f"{settings.frontend_url}/verify-email?{urlencode({'token': token})}"
    send_email(
        to=to,
        subject="Confirm your CareerPilot email",
        body=(
            f"Hi {full_name},\n\nConfirm this is your email address so CareerPilot can send you "
            f"follow-up reminders:\n\n{link}\n\n"
            f"The link expires in {settings.email_verification_expire_hours} hours. "
            "If you didn't create an account, ignore this email.\n"
        ),
    )


@router.post(
    "/register",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
def register(
    payload: UserCreate, request: Request, response: Response, background: BackgroundTasks, db: DbSession
) -> SessionResponse:
    """Create an account and sign in straight away. A confirmation email is sent in the background."""
    rate_limit.hit(
        db,
        f"signup:{_client_ip(request)}",
        rate_limit.Limit(get_settings().signup_max_per_ip_per_hour, timedelta(hours=1)),
        "Too many accounts were created from your network. Please try again later.",
    )
    user = user_service.create_user(db, payload)
    rate_limit.record(db, f"verify-email:{user.id}")
    background.add_task(_send_verification_email, user.email, user.full_name, user.id)
    return _sign_in(request, response, db, user)


@router.post(
    "/login",
    response_model=SessionResponse,
    responses={
        401: {"description": "Wrong email or password"},
        429: {"description": "Too many failed attempts; see the Retry-After header"},
    },
)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, response: Response, db: DbSession
) -> SessionResponse:
    """OAuth2 password flow. The body is a FORM (not JSON) with `username` and `password` fields.

    The spec calls the field `username`; we put the email in it. Using the standard
    shape is what makes the "Authorize" button in /docs work.
    """
    email = user_service.normalize_email(form.username)
    ip_address = _client_ip(request)

    # Check BEFORE verifying the password, so a locked-out guesser learns nothing.
    login_throttle.check_allowed(db, email, ip_address)
    user = user_service.authenticate(db, email, form.password)
    if user is None:
        login_throttle.record_failure(db, email, ip_address)
        raise UnauthorizedError("Incorrect email or password")
    login_throttle.clear_failures(db, email)
    return _sign_in(request, response, db, user)


@router.post(
    "/google",
    response_model=SessionResponse,
    responses={
        401: {"description": "Invalid Google credential"},
        503: {"description": "Google sign-in not configured or unavailable"},
    },
)
def google_login(
    payload: GoogleLogin, request: Request, response: Response, db: DbSession
) -> SessionResponse:
    """Exchange a Google ID token (from the "Sign in with Google" button) for a session.

    Works for both sign-up and sign-in: the account is created on first use.
    """
    client_id = get_settings().google_client_id
    if not client_id:
        raise ServiceUnavailableError("Google sign-in is not enabled on this server")
    identity = verify_google_id_token(payload.credential, client_id)
    return _sign_in(request, response, db, user_service.login_with_google(db, identity))


@router.post(
    "/refresh",
    response_model=SessionResponse,
    responses={401: {"description": "The session has ended; sign in again"}},
)
def refresh(response: Response, db: DbSession, refresh_token: RefreshCookie = None) -> SessionResponse:
    """Renew the access token using the refresh cookie (also rotates the refresh token).

    The frontend calls this when the access token is about to expire, and on page load
    to find out whether the browser is signed in.
    """
    try:
        renewal = sessions.refresh(db, refresh_token)
    except UnauthorizedError as exc:
        # Can't use `response` here: raising would discard its headers. Clear the dead cookies.
        failed = JSONResponse({"detail": exc.detail}, status_code=401, headers=exc.headers)
        clear_session_cookies(failed)
        return failed  # type: ignore[return-value]
    return _session_response(response, renewal.user, renewal.session, renewal.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out this browser")
def logout(request: Request, response: Response, db: DbSession, refresh_token: RefreshCookie = None) -> None:
    """Ends the session and clears the cookies. Works even if the access token already expired."""
    session = sessions.find_by_refresh_token(db, refresh_token)
    if session is None and (token := request.cookies.get(ACCESS_COOKIE)):
        claims = decode_access_token(token)
        session = db.get(UserSession, claims.session_id) if claims else None
    if session is not None:
        sessions.revoke(db, session)
    clear_session_cookies(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out every device")
def logout_all(auth: CurrentAuth, response: Response, db: DbSession) -> None:
    sessions.revoke_all(db, auth.user.id)
    clear_session_cookies(response)


@router.get("/sessions", response_model=list[SessionRead], summary="Devices where you are signed in")
def list_sessions(auth: CurrentAuth, db: DbSession) -> list[SessionRead]:
    return [
        SessionRead.model_validate(session).model_copy(update={"current": session.id == auth.session.id})
        for session in sessions.list_active(db, auth.user.id)
    ]


@router.delete(
    "/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out one device"
)
def revoke_session(session_id: int, auth: CurrentAuth, db: DbSession) -> None:
    session = sessions.get_active(db, session_id, auth.user.id)
    if session is None:
        raise NotFoundError("Session not found")
    sessions.revoke(db, session)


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


@router.patch("/me", response_model=UserRead, summary="Update name, skills or reminder preference")
def update_me(payload: ProfileUpdate, user: CurrentUser, db: DbSession) -> User:
    return user_service.update_profile(db, user, payload)


@router.get("/me/resume", response_model=ResumeRead, summary="Your saved resume (plain text)")
def get_resume(user: CurrentUser) -> ResumeRead:
    return ResumeRead(text=resume.get_text(user), updated_at=user.resume_updated_at)


@router.put("/me/resume", response_model=ResumeRead, summary="Save your resume; empty text removes it")
def save_resume(payload: ResumeUpdate, user: CurrentUser, db: DbSession) -> ResumeRead:
    user = resume.save_text(db, user, payload.text)
    return ResumeRead(text=resume.get_text(user), updated_at=user.resume_updated_at)


@router.post(
    "/me/resume/extract",
    response_model=ResumeRead,
    summary="Read the text of a resume file (PDF, DOCX, TXT); nothing is saved",
)
def extract_resume(
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, File(description="PDF, Word (.docx) or text, up to 2 MB")],
) -> ResumeRead:
    rate_limit.hit(
        db,
        f"resume-extract:{user.id}",
        rate_limit.Limit(20, timedelta(hours=1)),
        "Too many files in the last hour. Paste the text of your resume instead.",
    )
    text = resume.extract_text(file.filename or "", file.file.read(resume.MAX_FILE_BYTES + 1))
    return ResumeRead(text=text, updated_at=None)


@router.post(
    "/change-password",
    response_model=UserRead,
    responses={400: {"description": "Current password is incorrect"}},
    summary="Change (or, for Google-only accounts, set) the password",
)
def change_password(payload: ChangePassword, auth: CurrentAuth, db: DbSession) -> User:
    """Signs out every OTHER device; this one stays signed in."""
    return user_service.change_password(db, auth.user, payload, keep_session_id=auth.session.id)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT, summary="Delete the account and all its data")
def delete_me(payload: DeleteAccount, user: CurrentUser, response: Response, db: DbSession) -> None:
    user_service.delete_account(db, user, payload)
    clear_session_cookies(response)


@router.post("/verify-email", response_model=Message, summary="Confirm the email address")
def verify_email(payload: VerifyEmail, db: DbSession) -> Message:
    user_service.verify_email(db, payload.token)
    return Message(detail="Thanks! Your email address is confirmed.")


@router.post(
    "/verify-email/resend",
    response_model=Message,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send the confirmation email again",
)
def resend_verification(user: CurrentUser, db: DbSession, background: BackgroundTasks) -> Message:
    if user.email_verified:
        raise BadRequestError("Your email address is already confirmed")
    # The sign-up email counts too: it was sent moments ago, so "resend" right away is blocked.
    rate_limit.hit(
        db, f"verify-email:{user.id}", RESEND_LIMITS, "Please wait a minute before asking for another email."
    )
    background.add_task(_send_verification_email, user.email, user.full_name, user.id)
    return Message(detail=f"We've sent a confirmation link to {user.email}.")
