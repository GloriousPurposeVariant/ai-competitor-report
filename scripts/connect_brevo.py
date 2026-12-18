"""Connect one customer's Brevo account from a private environment file."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx
from pydantic import EmailStr, Field, HttpUrl, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.connection_schemas import ConnectionDetail
from app.email_errors import ERROR_MESSAGES


class ConnectionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    customer_api_key: SecretStr = Field(min_length=16)
    brevo_api_key: SecretStr = Field(min_length=16, max_length=4096)
    brevo_sender_email: EmailStr
    api_base_url: HttpUrl = HttpUrl("http://api:8000")

    @field_validator("api_base_url")
    @classmethod
    def private_or_https(cls, value: HttpUrl) -> HttpUrl:
        if (
            value.username
            or value.password
            or value.query
            or value.fragment
            or value.path not in {None, "/"}
        ):
            raise ValueError("Use a base URL without credentials, paths, queries or fragments")
        if value.scheme != "https" and value.host not in {"api", "localhost", "127.0.0.1", "[::1]"}:
            raise ValueError("Use HTTPS outside the local Docker environment")
        return value


class ConnectionSetupError(Exception):
    pass


async def connect(settings: ConnectionSettings) -> ConnectionDetail:
    if settings.brevo_api_key.get_secret_value().startswith("xsmtpsib-"):
        raise ConnectionSetupError(
            "Use a Brevo API key from Settings > SMTP & API > API Keys & MCP. "
            "An SMTP key cannot connect through this API."
        )
    try:
        async with httpx.AsyncClient(timeout=45, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                str(settings.api_base_url).rstrip("/") + "/connections/brevo",
                headers={"Authorization": "Bearer " + settings.customer_api_key.get_secret_value()},
                json={
                    "api_key": settings.brevo_api_key.get_secret_value(),
                    "sender_email": str(settings.brevo_sender_email),
                },
            )
    except httpx.HTTPError:
        raise ConnectionSetupError(
            "Could not reach the API. Check Docker services and API_BASE_URL."
        ) from None
    try:
        body = response.json()
    except ValueError:
        raise ConnectionSetupError("The API returned an invalid response.") from None
    if response.status_code != 201:
        detail = body.get("detail", body) if isinstance(body, dict) else {}
        code = detail.get("error_code") if isinstance(detail, dict) else None
        message = (
            ERROR_MESSAGES.get(code, "Check the customer key, sender and backend configuration.")
            if isinstance(code, str)
            else "Check the customer key, sender and backend configuration."
        )
        raise ConnectionSetupError(f"Connection rejected (HTTP {response.status_code}). {message}")
    try:
        connection = ConnectionDetail.model_validate(body)
    except ValidationError:
        raise ConnectionSetupError("The API returned invalid connection metadata.") from None
    if connection.provider != "brevo" or connection.status != "active":
        raise ConnectionSetupError("The API did not confirm an active Brevo connection.")
    return connection


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    args = parser.parse_args()
    if not args.env_file.is_file():
        print(
            "Create the private environment file described in docs/brevo.md first.", file=sys.stderr
        )
        return 1
    try:
        settings = ConnectionSettings(_env_file=args.env_file)
        result = asyncio.run(connect(settings))
    except (ValidationError, OSError):
        print(
            "Check CUSTOMER_API_KEY, BREVO_API_KEY, BREVO_SENDER_EMAIL "
            "and API_BASE_URL in the private file.",
            file=sys.stderr,
        )
        return 1
    except ConnectionSetupError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result.model_dump(mode="json")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
