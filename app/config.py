from typing import Literal

from pydantic import Field, SecretStr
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
