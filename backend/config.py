"""Application settings, loaded from environment variables / the project-root .env file.

Nothing secret has a default value: DATABASE_URL and JWT_SECRET_KEY must be provided.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"  # development | production
    database_url: str
    jwt_secret_key: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    remember_me_expire_minutes: int = 60 * 24 * 7
    reset_token_expire_minutes: int = 30

    cors_origins: str = "http://localhost:8501"  # comma separated, explicit origins only
    frontend_url: str = "http://localhost:8501"

    # First admin account, created at startup if no admin exists yet.
    admin_email: str | None = None
    admin_password: str | None = None
    admin_name: str = "Administrator"

    # Login throttling
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    # Optional SMTP for password-reset e-mails. If unset, the reset link is written to the server log.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@arzadzz.local"
    # DEV ONLY: include the reset token in the API response (never enable in production).
    expose_reset_token: bool = False

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard(cls, v: str) -> str:
        if "*" in v:
            raise ValueError("CORS_ORIGINS must list explicit origins (no wildcard) because credentials are used")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and s.expose_reset_token:
        raise RuntimeError("EXPOSE_RESET_TOKEN must be false in production")
    return s
