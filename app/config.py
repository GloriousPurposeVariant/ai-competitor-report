from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read local configuration without exposing credentials in representations."""

    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    app_env: Literal["local", "test", "production"] = "local"
    db_host: str = "postgres"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "competitor"
    db_user: str = "competitor"
    db_password: SecretStr | None = None
    api_key_pepper: SecretStr | None = Field(default=None, min_length=32)
    llm_provider: Literal["gemini", "anthropic"] = "gemini"
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    n8n_webhook_url: HttpUrl = HttpUrl("http://n8n:5678/webhook/competitive-analysis")
    internal_api_base_url: HttpUrl = HttpUrl("http://api:8000")
    n8n_webhook_token: SecretStr | None = Field(default=None, min_length=32)
    n8n_callback_secret: SecretStr | None = Field(default=None, min_length=32)
    n8n_request_timeout_seconds: float = Field(default=10, gt=0, le=60)
    n8n_max_attempts: int = Field(default=3, ge=1, le=5)
    n8n_retry_delay_seconds: float = Field(default=1, ge=0, le=10)
    analysis_timeout_minutes: float = Field(default=15, ge=1, le=1440)
    queued_timeout_minutes: float = Field(default=1, ge=1, le=60)
    reaper_interval_seconds: float = Field(default=30, gt=0, le=300)
    reaper_enabled: bool = False

    @field_validator("n8n_webhook_url", "internal_api_base_url")
    @classmethod
    def service_url_without_credentials(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password or value.query or value.fragment:
            raise ValueError(
                "Service URLs must not contain credentials, query strings or fragments"
            )
        return value
