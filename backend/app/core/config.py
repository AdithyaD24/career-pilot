"""Application settings.

All configuration comes from environment variables (or a local `.env` file),
validated by Pydantic. Nothing else in the app should call `os.getenv`:
import `get_settings()` instead, so every setting is typed, documented and
validated in one place.
"""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SECRET_KEY = "dev-only-insecure-secret-key-change-me-0000"  # noqa: S105 (rejected in production)

DEFAULT_CANDIDATE_SKILLS = [
    "react",
    "next.js",
    "nextjs",
    "typescript",
    "javascript",
    "python",
    "fastapi",
    "django",
    "postgresql",
    "rest api",
    "docker",
    "git",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "CareerPilot API"
    app_version: str = "2.3.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # SQLite file locally; PostgreSQL (e.g. Supabase) in production. See app/db/session.py.
    database_url: str = "sqlite:///./career_pilot.db"
    # Connection pool, per worker process. Keep pool_size * workers * replicas under
    # your Postgres connection limit (Supabase free tier: 60 direct / pooler limits vary).
    db_pool_size: int = 5
    db_max_overflow: int = 5
    # Recycle connections before poolers/firewalls silently drop idle ones.
    db_pool_recycle_seconds: int = 300

    # `NoDecode` lets us accept a plain comma-separated string such as
    # CORS_ORIGINS=http://a.com,http://b.com instead of a JSON list.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    # Skills given to the demo account. Real users set their own on the Settings page.
    candidate_skills: Annotated[list[str], NoDecode] = DEFAULT_CANDIDATE_SKILLS

    # JWT signing key. Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"
    # SecretStr keeps it out of logs and reprs; read it with .get_secret_value().
    secret_key: SecretStr = SecretStr(DEV_SECRET_KEY)
    jwt_algorithm: Literal["HS256"] = "HS256"
    # Sessions. The access token is short-lived; the browser renews it with the refresh
    # token (an httpOnly cookie) while the session is alive. See app/services/sessions.py.
    access_token_expire_minutes: int = 15
    # A session ends after this many days without use...
    refresh_token_idle_days: int = 7
    # ...and after this many days in total, however active (then the user signs in again).
    session_max_days: int = 30
    # Cookies: Secure (HTTPS only) defaults to on in production. COOKIE_DOMAIN is only
    # needed when the API and the site are on different subdomains (e.g. ".example.com").
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict"] = "lax"
    cookie_domain: str | None = None

    # Public URL of the frontend; used to build links in emails (password reset).
    frontend_url: str = "http://localhost:3000"

    # "Sign in with Google": the OAuth client ID from Google Cloud Console
    # (APIs & Services -> Credentials). Leave empty to disable Google sign-in.
    google_client_id: str | None = None

    # Needed for Gmail sync (exchanging the authorization code for a refresh token).
    google_client_secret: SecretStr | None = None

    password_reset_expire_minutes: int = 30
    email_verification_expire_hours: int = 48

    # --- Automatic pipeline -------------------------------------------------
    # Open-source model served by Ollama (https://ollama.com), e.g. http://localhost:11434.
    # Empty: messages are classified by the built-in keyword rules only.
    ollama_url: str | None = None
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = 90
    # Detections at least this confident change the status automatically; weaker ones
    # become suggestions the user confirms.
    auto_apply_min_confidence: float = 0.75
    # Mail sync (Gmail, Outlook, IMAP). The GMAIL_* names from v2.0 still work.
    mail_sync_interval_minutes: int = Field(
        default=15, validation_alias=AliasChoices("mail_sync_interval_minutes", "gmail_sync_interval_minutes")
    )
    mail_initial_lookback_days: int = Field(
        default=30, validation_alias=AliasChoices("mail_initial_lookback_days", "gmail_initial_lookback_days")
    )
    mail_max_messages_per_sync: int = Field(
        default=50, validation_alias=AliasChoices("mail_max_messages_per_sync", "gmail_max_messages_per_sync")
    )
    # Outlook sync: an app registration in Microsoft Entra ID (portal.azure.com) with the
    # delegated Graph permissions Mail.Read, User.Read and offline_access, and the redirect URI
    # {FRONTEND_URL}/integrations/outlook/callback. Leave empty to hide "Connect Outlook".
    microsoft_client_id: str | None = None
    microsoft_client_secret: SecretStr | None = None
    # "common" allows personal (Outlook.com) and work/school accounts.
    microsoft_tenant: str = "common"
    # IMAP sync for other providers (Yahoo, iCloud, Zoho, ...) with an app password.
    imap_enabled: bool = True
    # "Add from job link": job pages fetched per user per hour.
    link_lookups_per_hour: int = 30
    # "Tailor resume" requests per user per hour (each can take a minute of AI time).
    tailor_per_hour: int = 20
    # Pasted messages per user per hour (each can take seconds of AI time).
    paste_max_per_hour: int = 30
    # The worker emails a daily digest of follow-ups that are due (verified emails only).
    follow_up_reminders_enabled: bool = True
    # Encrypts stored mailbox secrets (OAuth refresh tokens, IMAP app passwords). Derived from
    # SECRET_KEY when empty; set it separately if you may rotate SECRET_KEY (rotating either
    # means every mailbox must be connected again).
    token_encryption_key: SecretStr | None = None

    # Outgoing email. With no SMTP_HOST, emails are written to the log instead (fine for dev).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = True
    email_from: str = "CareerPilot <no-reply@careerpilot.local>"

    # Login throttling: after this many failed logins within the window, further
    # attempts get 429 Too Many Requests until the window passes.
    login_max_failures_per_email: int = 5
    login_max_failures_per_ip: int = 20
    login_window_minutes: int = 15
    # New accounts per IP address per hour (stops scripted mass sign-ups).
    signup_max_per_ip_per_hour: int = 10

    # Insert a demo user and demo jobs on startup when the table is empty. Never enable in production.
    seed_demo_data: bool = False
    # Interactive API docs (/docs, /redoc). Defaults to off in production.
    docs_enabled: bool | None = None

    @field_validator("cors_origins", "candidate_skills", mode="before")
    @classmethod
    def split_comma_separated(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Supabase and most hosts hand out postgres:// or postgresql:// URLs. SQLAlchemy would
        # then look for psycopg2, but we ship psycopg 3, so name the driver explicitly.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("cookie_secure", "cookie_domain", "microsoft_client_id", mode="before")
    @classmethod
    def empty_means_unset(cls, value: object) -> object:
        # docker compose passes unset variables as "": treat that as "use the default".
        return None if value == "" else value

    @field_validator("ollama_url")
    @classmethod
    def empty_ollama_url_means_disabled(cls, value: str | None) -> str | None:
        return value.rstrip("/") if value else None

    @field_validator("frontend_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def require_real_secret_in_production(self) -> Self:
        # Fail fast at startup rather than run production with a guessable signing key.
        key = self.secret_key.get_secret_value()
        if self.is_production and (key == DEV_SECRET_KEY or len(key) < 32):
            raise ValueError(
                "SECRET_KEY must be set to a random value of at least 32 characters in production"
            )
        return self

    @field_validator("candidate_skills")
    @classmethod
    def lowercase_skills(cls, value: list[str]) -> list[str]:
        return [skill.lower() for skill in value]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure if self.cookie_secure is not None else self.is_production

    @property
    def show_docs(self) -> bool:
        return self.docs_enabled if self.docs_enabled is not None else not self.is_production


@lru_cache
def get_settings() -> Settings:
    """Build settings once per process and reuse them."""
    return Settings()
