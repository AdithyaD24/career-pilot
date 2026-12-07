from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field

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


class Token(BaseModel):
    """OAuth2 token response. These exact field names are what the OAuth2 spec and /docs expect."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105 (not a secret)
    expires_in: int = Field(description="Seconds until the token expires")


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=1, max_length=4096, description="Google ID token from the browser")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: Password


class Message(BaseModel):
    detail: str
