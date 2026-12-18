"""Small curl client that keeps customer keys out of arguments and output."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from pydantic import HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.analysis_state import ERROR_MESSAGES as ANALYSIS_ERRORS
from app.api_errors import DETAIL_ERRORS, STATUS_ERRORS
from app.email_errors import ERROR_MESSAGES as EMAIL_ERRORS
from app.security import customer_id_from_key

SAFE_CODES = (
    set(ANALYSIS_ERRORS)
    | set(EMAIL_ERRORS)
    | {code for code, _ in (*DETAIL_ERRORS.values(), *STATUS_ERRORS.values())}
)


class DemoError(Exception):
    pass


class DemoSettings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )
    customer_api_key: SecretStr
    api_base_url: HttpUrl = HttpUrl("http://api:8000")

    @field_validator("customer_api_key")
    @classmethod
    def valid_customer_key(cls, value: SecretStr) -> SecretStr:
        if customer_id_from_key(value.get_secret_value()) is None:
            raise ValueError("Use the saved application customer key")
        return value

    @field_validator("api_base_url")
    @classmethod
    def secure_base_url(cls, value: HttpUrl) -> HttpUrl:
        if (
            value.username
            or value.password
            or value.query
            or value.fragment
            or value.path not in {None, "/"}
        ):
            raise ValueError("Use a base URL without credentials, query or path")
        if value.scheme != "https" and value.host not in {"api", "localhost", "127.0.0.1", "[::1]"}:
            raise ValueError("Remote APIs require HTTPS")
        return value


def safe_code(value: Any) -> str:
    return value if isinstance(value, str) and value in SAFE_CODES else "request_failed"


class CurlClient:
    def __init__(self, settings: DemoSettings) -> None:
        self.settings = settings

    def request(self, method: str, path: str, body: Any = None) -> tuple[int, bytes]:
        if not path.startswith("/") or path.startswith("//"):
            raise DemoError("Invalid API path.")
        with TemporaryDirectory(prefix="competitor-demo-") as temporary:
            output = Path(temporary) / "response"
            command = [
                "curl",
                "--disable",
                "--silent",
                "--noproxy",
                "*",
                "--proto",
                "=http,https",
                "--connect-timeout",
                "10",
                "--max-time",
                "45",
                "--max-filesize",
                "5000000",
                "--request",
                method,
                "--header",
                "@-",
                "--output",
                str(output),
                "--write-out",
                "%{http_code}",
            ]
            if body is not None:
                payload = Path(temporary) / "request.json"
                payload.write_text(json.dumps(body), encoding="utf-8")
                command.extend(["--data-binary", "@" + str(payload)])
            command.append(str(self.settings.api_base_url).rstrip("/") + path)
            headers = (
                "Authorization: Bearer "
                + self.settings.customer_api_key.get_secret_value()
                + "\nContent-Type: application/json\n"
            ).encode()
            try:
                result = subprocess.run(
                    command, input=headers, capture_output=True, timeout=50, check=False
                )
            except (OSError, subprocess.TimeoutExpired):
                raise DemoError(
                    "Could not complete the API request. No automatic retry was made."
                ) from None
            if result.returncode or not result.stdout.strip().isdigit():
                raise DemoError("Could not complete the API request. No automatic retry was made.")
            return int(result.stdout), output.read_bytes()

    def json(self, method: str, path: str, body: Any = None, expected: int = 200) -> Any:
        status, raw = self.request(method, path, body)
        try:
            result = json.loads(raw)
        except ValueError:
            raise DemoError("The API returned an invalid JSON response.") from None
        if status != expected:
            detail = result.get("detail", result) if isinstance(result, dict) else {}
            code = (
                safe_code(detail.get("error_code"))
                if isinstance(detail, dict)
                else "request_failed"
            )
            raise DemoError(f"API request failed (HTTP {status}, {code}).")
        return result
