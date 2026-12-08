from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

# Argon2 has no 72-byte limit (unlike bcrypt), but cap length so huge inputs can't be used for DoS.
Password = Annotated[str, Field(min_length=8, max_length=128)]


class UserCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: Password


class UserRead(BaseModel):
    """What the API reveals about a user. Note: no password hash."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    created_at: datetime
    has_password: bool = Field(description="False for Google-only accounts")
    google_linked: bool
    email_verified: bool
    skills: list[str]
    email_reminders: bool


class Token(BaseModel):
    """OAuth2 token response. These exact field names are what the OAuth2 spec and /docs expect."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105 (not a secret)
    expires_in: int = Field(description="Seconds until the token expires")


class SessionResponse(Token):
    """Returned by every sign-in and by /auth/refresh. Browsers also get the tokens as cookies."""

    csrf_token: str = Field(description="Send as the X-CSRF-Token header on cookie-authenticated changes")
    session_expires_at: datetime = Field(description="When the session ends unless it is used again")
    user: UserRead


def _clean_skills(skills: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for skill in (s.strip() for s in skills):
        if skill and skill.lower() not in seen:
            seen.add(skill.lower())
            cleaned.append(skill)
    return cleaned


UserSkills = Annotated[
    list[Annotated[str, Field(max_length=50)]], Field(max_length=60), AfterValidator(_clean_skills)
]


class ProfileUpdate(BaseModel):
    """PATCH /auth/me: only the fields sent change."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    skills: UserSkills | None = None
    email_reminders: bool | None = None


class ChangePassword(BaseModel):
    current_password: str | None = Field(
        default=None,
        max_length=128,
        description="Required unless the account has no password yet (Google-only)",
    )
    new_password: Password


class DeleteAccount(BaseModel):
    confirm: Literal["DELETE"] = Field(description='Type "DELETE" to confirm')
    password: str | None = Field(
        default=None, max_length=128, description="Required if the account has a password"
    )


class VerifyEmail(BaseModel):
    token: str = Field(min_length=20, max_length=2000)


class SessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_agent: str
    ip_address: str
    created_at: datetime
    last_used_at: datetime
    current: bool = False


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=1, max_length=4096, description="Google ID token from the browser")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: Password


class Message(BaseModel):
    detail: str
