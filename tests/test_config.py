import pytest
from pydantic import SecretStr, ValidationError
from pydantic_settings import SettingsConfigDict

from app.core.config import Settings


def test_development_configuration_allows_unconfigured_supabase() -> None:
    settings = Settings(app_environment="development", _env_file=None)

    assert settings.has_supabase_configuration is False


def test_production_configuration_requires_supabase_and_session_secret() -> None:
    with pytest.raises(ValidationError, match="Production configuration is missing"):
        Settings(app_environment="production", _env_file=None)


def test_total_upload_limit_must_cover_individual_upload_limit() -> None:
    with pytest.raises(ValidationError, match="MAX_REPORT_ATTACHMENT_BYTES"):
        Settings(max_attachment_bytes=20, max_report_attachment_bytes=19)


def test_allowed_hosts_accept_comma_separated_environment_value(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ALLOWED_HOSTS=localhost,127.0.0.1\n", encoding="utf-8")

    class EnvSettings(Settings):
        model_config = SettingsConfigDict(env_file=env_file, extra="ignore")

    assert EnvSettings().app_allowed_hosts == ("localhost", "127.0.0.1")


def test_production_rejects_manager_email_outside_allowlist() -> None:
    with pytest.raises(ValidationError, match="APP_INITIAL_MANAGER_EMAILS"):
        Settings(
            _env_file=None,
            app_environment="production",
            app_session_secret=SecretStr("a" * 32),
            app_public_url="https://feedback.example.com",
            app_management_email_allowlist=("viewer@example.com",),
            app_initial_manager_emails=("manager@example.com",),
            supabase_url="https://project.supabase.co",
            supabase_service_role_key=SecretStr("sb_secret_test"),
        )
