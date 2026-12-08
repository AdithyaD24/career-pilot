"""The session cookies.

- cp_access:  the short-lived access token, sent with every API request.
- cp_refresh: the refresh token, sent ONLY to /api/v1/auth/* (its `path`), so it
              travels as rarely as possible.

Both are httpOnly (page scripts can't read them, so an XSS bug can't steal them),
Secure in production (HTTPS only) and SameSite=Lax (other sites can't make the
browser send them with their requests).

The browser treats localhost:3000 and localhost:8000 as the same site, so this works
in development. In production, serve the API and the site from the same site, e.g.
app.example.com and api.example.com (set COOKIE_DOMAIN only if the frontend must read
or share the cookies across subdomains; it doesn't need to here).
"""

from datetime import datetime

from fastapi import Response

from app.core.config import get_settings
from app.db.base import as_utc, utcnow

ACCESS_COOKIE = "cp_access"
REFRESH_COOKIE = "cp_refresh"
REFRESH_PATH = "/api/v1/auth"


def _options() -> dict:
    settings = get_settings()
    return {
        "httponly": True,
        "secure": settings.secure_cookies,
        "samesite": settings.cookie_samesite,
        "domain": settings.cookie_domain,
    }


def set_session_cookies(
    response: Response, access_token: str, refresh_token: str | None, session_expires_at: datetime
) -> None:
    settings = get_settings()
    response.set_cookie(
        ACCESS_COOKIE, access_token, max_age=settings.access_token_expire_minutes * 60, path="/", **_options()
    )
    if refresh_token is not None:
        max_age = max(0, int((as_utc(session_expires_at) - utcnow()).total_seconds()))
        response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=max_age, path=REFRESH_PATH, **_options())


def clear_session_cookies(response: Response) -> None:
    options = _options()
    options.pop("httponly")
    response.delete_cookie(ACCESS_COOKIE, path="/", **options)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, **options)
