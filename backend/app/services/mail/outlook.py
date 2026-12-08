"""Outlook (Outlook.com, Hotmail, Live, Microsoft 365), read-only, through Microsoft Graph.

Flow (OAuth 2.0 authorization code with PKCE):
1. GET /integrations/outlook/authorize returns Microsoft's sign-in URL, with a
   signed `state` naming the user, and the PKCE `code_verifier` the browser keeps.
2. Microsoft redirects to {FRONTEND_URL}/integrations/outlook/callback?code=...&state=...
3. That page POSTs code, state and code_verifier to /integrations/outlook/connect;
   we check the state, exchange the code for a refresh token and store it encrypted.

Microsoft rotates refresh tokens: every refresh returns a new one, which replaces
the stored one. Microsoft has no endpoint for an app to revoke its own refresh
token, so disconnecting forgets it here; the user can also remove the app at
https://account.microsoft.com/privacy/app-access.
"""

import base64
import hashlib
import logging
import secrets
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.core import http
from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.core.security import create_oauth_state, oauth_state_matches
from app.models import MailConnection, MailProvider
from app.services.classifier import MessageInput
from app.services.mail.base import (
    FetchedMessage,
    MailAuthError,
    MailUnavailableError,
    html_to_text,
    looks_job_related,
    tidy,
)
from app.services.mail.store import save_connection

logger = logging.getLogger(__name__)

LABEL = "Outlook"
GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = "offline_access https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/User.Read"
# Most inbox messages a sync looks through (recruiter mail is picked out locally).
MAX_SCAN = 300


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.microsoft_client_id and settings.microsoft_client_secret)


def _login_url(endpoint: str) -> str:
    return f"https://login.microsoftonline.com/{get_settings().microsoft_tenant}/oauth2/v2.0/{endpoint}"


def redirect_uri() -> str:
    return f"{get_settings().frontend_url}/integrations/outlook/callback"


def _client() -> dict[str, str]:
    settings = get_settings()
    secret = settings.microsoft_client_secret
    return {
        "client_id": settings.microsoft_client_id or "",
        "client_secret": secret.get_secret_value() if secret else "",
    }


def authorization_url(user_id: int) -> tuple[str, str]:
    """Microsoft's sign-in URL, and the PKCE code_verifier the browser must send back."""
    if not is_configured():
        raise ServiceUnavailableError("Outlook sync is not configured on this server")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "client_id": get_settings().microsoft_client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri(),
        "response_mode": "query",
        "scope": SCOPES,
        "state": create_oauth_state(user_id, MailProvider.outlook.value),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{_login_url('authorize')}?{urlencode(params)}", verifier


def _token(form: dict[str, str]) -> dict:
    return http.request_json("POST", _login_url("token"), form={**_client(), "scope": SCOPES, **form})


def _graph_get(url: str, access_token: str, params: dict | None = None) -> dict:
    return http.request_json(
        "GET",
        url if url.startswith("https://") else f"{GRAPH}{url}",
        params=params,
        headers={"Authorization": f"Bearer {access_token}", "Prefer": 'outlook.body-content-type="text"'},
    )


def connect(db: Session, user_id: int, code: str, state: str, code_verifier: str) -> MailConnection:
    if not is_configured():
        raise ServiceUnavailableError("Outlook sync is not configured on this server")
    if not oauth_state_matches(state, user_id, MailProvider.outlook.value):
        raise BadRequestError(
            "This sign-in link has expired or belongs to another session. Please try again."
        )
    try:
        tokens = _token(
            {
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri(),
                "code_verifier": code_verifier,
            }
        )
    except http.HttpError as exc:
        logger.info("Outlook code exchange failed: %s", exc)
        raise BadRequestError("Microsoft sign-in failed or expired. Please try again.") from None
    except OSError:
        raise ServiceUnavailableError("Could not reach Microsoft. Please try again.") from None

    granted = {scope.rsplit("/", 1)[-1].lower() for scope in str(tokens.get("scope", "")).split()}
    if "mail.read" not in granted:
        raise BadRequestError("Please allow CareerPilot to read your mail to enable sync")
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise BadRequestError("Microsoft did not grant offline access. Please try connecting again.")
    try:
        me = _graph_get("/me", tokens["access_token"], {"$select": "mail,userPrincipalName"})
    except (http.HttpError, OSError):
        raise ServiceUnavailableError("Could not reach Outlook. Please try again.") from None
    return save_connection(
        db,
        user_id,
        MailProvider.outlook,
        account_email=str(me.get("mail") or me.get("userPrincipalName") or ""),
        secret=refresh_token,
    )


def revoke(connection: MailConnection) -> None:
    """Nothing to call: Microsoft offers apps no refresh-token revocation (see the module docstring)."""


def _access_token(connection: MailConnection) -> str:
    refresh_token = decrypt(connection.encrypted_secret)
    if refresh_token is None:
        raise MailAuthError("Stored Outlook authorization can't be read (encryption key changed)")
    try:
        tokens = _token({"refresh_token": refresh_token, "grant_type": "refresh_token"})
    except http.HttpError as exc:
        if exc.status in (400, 401):
            raise MailAuthError("Outlook access was revoked or expired") from None
        raise MailUnavailableError(str(exc)) from None
    if tokens.get("refresh_token"):
        connection.encrypted_secret = encrypt(tokens["refresh_token"])  # rotated: keep the new one
    return tokens["access_token"]


def parse_message(raw: dict) -> tuple[MessageInput, datetime]:
    address = (raw.get("from") or {}).get("emailAddress") or {}
    name, email = address.get("name", ""), address.get("address", "")
    sender = f"{name} <{email}>" if name and email else email or name
    body = raw.get("body") or {}
    text = body.get("content", "")
    if body.get("contentType") == "html":  # we ask for text, but be safe
        text = html_to_text(text)
    received = datetime.fromisoformat(raw["receivedDateTime"].replace("Z", "+00:00"))
    return MessageInput(body=tidy(text), subject=raw.get("subject") or "", sender=sender), received


def fetch(
    connection: MailConnection, *, since: datetime, limit: int, seen: Callable[[str], bool]
) -> list[FetchedMessage]:
    token = _access_token(connection)
    url: str | None = "/me/mailFolders/inbox/messages"
    params: dict | None = {
        "$filter": f"receivedDateTime ge {since.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "$orderby": "receivedDateTime desc",
        "$select": "id,subject,from,receivedDateTime,body",
        "$top": "50",
    }
    fetched: list[FetchedMessage] = []
    scanned = 0
    try:
        while url and scanned < MAX_SCAN and len(fetched) < limit:
            page = _graph_get(url, token, params)
            for raw in page.get("value", []):
                scanned += 1
                if seen(raw["id"]):
                    continue
                message, received = parse_message(raw)
                if looks_job_related(message):
                    fetched.append(FetchedMessage(raw["id"], message, received))
                    if len(fetched) >= limit:
                        break
            url, params = page.get("@odata.nextLink"), None  # the next link carries its own query
    except http.HttpError as exc:
        if exc.status == 401:
            raise MailAuthError("Outlook access was revoked or expired") from None
        raise MailUnavailableError(str(exc)) from None
    return fetched
