from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Feedback & Issue Tracker"
    app_environment: Literal["development", "test", "production"] = "development"
    app_session_secret: SecretStr | None = None
    app_allowed_hosts: Annotated[tuple[str, ...], NoDecode] = (
        "localhost",
        "127.0.0.1",
    )
    app_public_url: AnyHttpUrl = "http://127.0.0.1:8000"
    app_management_email_allowlist: Annotated[tuple[str, ...], NoDecode] = ()
    app_initial_manager_emails: Annotated[tuple[str, ...], NoDecode] = ()

    supabase_url: AnyHttpUrl | None = None
    supabase_service_role_key: SecretStr | None = None

    max_attachments_per_report: int = Field(default=5, ge=1, le=10)
    max_attachment_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    max_report_attachment_bytes: int = Field(default=75 * 1024 * 1024, ge=1)
    public_submission_rate_limit: int = Field(default=10, ge=1, le=100)
    public_submission_rate_window_seconds: int = Field(default=600, ge=60, le=86_400)
    management_login_rate_limit: int = Field(default=5, ge=1, le=50)
    management_login_rate_window_seconds: int = Field(default=600, ge=60, le=86_400)

    @field_validator(
        "app_allowed_hosts",
        "app_management_email_allowlist",
        "app_initial_manager_emails",
        mode="before",
    )
    @classmethod
    def parse_comma_separated_values(
        cls, value: str | tuple[str, ...]
    ) -> tuple[str, ...]:
        if isinstance(value, str):
            return tuple(host.strip() for host in value.split(",") if host.strip())
        return value

    @model_validator(mode="after")
    def validate_upload_limits(self) -> Settings:
        if self.max_report_attachment_bytes < self.max_attachment_bytes:
            raise ValueError(
                "MAX_REPORT_ATTACHMENT_BYTES must be at least MAX_ATTACHMENT_BYTES."
            )
        return self

    @model_validator(mode="after")
    def validate_production_configuration(self) -> Settings:
        if self.app_environment != "production":
            return self

        missing: list[str] = []
        if self.app_session_secret is None:
            missing.append("APP_SESSION_SECRET")
        if self.supabase_url is None:
            missing.append("SUPABASE_URL")
        if self.supabase_service_role_key is None:
            missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if not self.app_management_email_allowlist:
            missing.append("APP_MANAGEMENT_EMAIL_ALLOWLIST")
        if missing:
            joined = ", ".join(missing)
            raise ValueError(f"Production configuration is missing: {joined}.")
        if len(self.app_session_secret.get_secret_value()) < 32:
            raise ValueError("APP_SESSION_SECRET must be at least 32 characters.")
        if self.app_public_url.scheme != "https":
            raise ValueError("APP_PUBLIC_URL must use HTTPS in production.")
        allowlist = {item.lower() for item in self.app_management_email_allowlist}
        managers = {item.lower() for item in self.app_initial_manager_emails}
        if not managers.issubset(allowlist):
            raise ValueError(
                "APP_INITIAL_MANAGER_EMAILS must be contained in "
                "APP_MANAGEMENT_EMAIL_ALLOWLIST."
            )
        return self

    @property
    def has_supabase_configuration(self) -> bool:
        return (
            self.supabase_url is not None and self.supabase_service_role_key is not None
        )

    @property
    def management_is_configured(self) -> bool:
        return self.has_supabase_configuration and bool(
            self.app_management_email_allowlist
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
