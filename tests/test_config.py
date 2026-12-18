import secrets
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings


def test_settings_load_env_without_exposing_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    credential = secrets.token_urlsafe(24)
    monkeypatch.setenv("DB_PASSWORD", credential)
    monkeypatch.setenv("LLM_API_KEY", credential)
    monkeypatch.setenv("API_KEY_PEPPER", credential)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", credential)
    monkeypatch.setenv("OAUTH_STATE_SECRET", credential)
    monkeypatch.setenv("EMAIL_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "chosen-by-user")

    settings = Settings()

    assert settings.llm_provider == "anthropic"
    assert settings.llm_model == "chosen-by-user"
    assert settings.db_password is not None
    assert settings.db_password.get_secret_value() == credential
    assert credential not in repr(settings)
    assert credential not in settings.model_dump_json()


def test_settings_read_dotenv_and_ignore_other_service_fields(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("API_KEY_PEPPER", raising=False)
    (tmp_path / ".env").write_text(
        "DB_PORT=5433\nN8N_PORT=5678\nLLM_PROVIDER=\nAPI_KEY_PEPPER=\n", encoding="utf-8"
    )
    settings = Settings()
    assert settings.db_port == 5433
    assert settings.llm_provider == "gemini"
    assert settings.api_key_pepper is None


@pytest.mark.parametrize(
    "name,value",
    [
        ("DB_PORT", "0"),
        ("LLM_PROVIDER", "unsupported"),
        ("API_KEY_PEPPER", "short"),
        ("OAUTH_STATE_SECRET", "short"),
        ("EMAIL_TOKEN_ENCRYPTION_KEY", "invalid"),
        ("GOOGLE_REDIRECT_URI", "http://app.example.com/oauth/google/callback"),
        ("GOOGLE_REDIRECT_URI", "https://app.example.com/callback?token=invalid"),
    ],
)
def test_settings_reject_invalid_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, value: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()
