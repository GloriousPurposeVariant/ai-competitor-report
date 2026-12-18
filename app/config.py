from typing import Literal

from cryptography.fernet import Fernet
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
    google_client_id: str = ""
    google_client_secret: SecretStr | None = Field(default=None, min_length=1)
    google_redirect_uri: HttpUrl = HttpUrl("http://localhost:8000/oauth/google/callback")
    oauth_state_secret: SecretStr | None = Field(default=None, min_length=32)
    email_token_encryption_key: SecretStr | None = None
    gmail_request_timeout_seconds: float = Field(default=15, gt=0, le=60)
    delivery_timeout_minutes: float = Field(default=5, ge=2, le=60)

    @field_validator("n8n_webhook_url", "internal_api_base_url", "google_redirect_uri")
    @classmethod
    def service_url_without_credentials(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password or value.query or value.fragment:
            raise ValueError(
                "Service URLs must not contain credentials, query strings or fragments"
            )
        return value

    @field_validator("google_redirect_uri")
    @classmethod
    def secure_google_redirect(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https" and value.host not in {"localhost", "127.0.0.1", "[::1]"}:
            raise ValueError("OAuth redirects require HTTPS except on loopback")
        return value

    @field_validator("email_token_encryption_key")
    @classmethod
    def valid_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            try:
                Fernet(value.get_secret_value())
            except (ValueError, TypeError):
                raise ValueError("Use a valid URL-safe base64 Fernet key") from None
        return value
