import secrets
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx
from pydantic import SecretStr, ValidationError

from scripts.connect_brevo import ConnectionSettings, ConnectionSetupError, connect


def settings(**extra):
    return ConnectionSettings(
        _env_file=None,
        customer_api_key=SecretStr(secrets.token_urlsafe(48)),
        brevo_api_key=SecretStr(secrets.token_urlsafe(48)),
        brevo_sender_email="sender@example.com",
        **extra,
    )


@respx.mock
async def test_private_setup_returns_only_public_connection_metadata():
    config = settings()
    now = datetime.now(UTC).isoformat()
    route = respx.post("http://api:8000/connections/brevo").mock(
        return_value=httpx.Response(
            201,
            json={
                "id": str(uuid4()),
                "provider": "brevo",
                "sender_email": "sender@example.com",
                "status": "active",
                "created_at": now,
                "updated_at": now,
                "api_key": config.brevo_api_key.get_secret_value(),
            },
        )
    )
    result = await connect(config)
    assert result.provider == "brevo"
    assert config.brevo_api_key.get_secret_value() not in result.model_dump_json()
    assert config.customer_api_key.get_secret_value() not in repr(config)
    assert (
        route.calls.last.request.headers["Authorization"]
        == "Bearer " + config.customer_api_key.get_secret_value()
    )


@pytest.mark.parametrize("status", [400, 401, 500, 302])
@respx.mock
async def test_setup_errors_never_echo_provider_details(status):
    config = settings()
    respx.post("http://api:8000/connections/brevo").mock(
        return_value=httpx.Response(
            status, json={"detail": {"message": config.brevo_api_key.get_secret_value()}}
        )
    )
    with pytest.raises(ConnectionSetupError) as error:
        await connect(config)
    assert config.brevo_api_key.get_secret_value() not in str(error.value)
    assert len(respx.calls) == 1


@pytest.mark.parametrize(
    "url", ["http://example.com", "https://user@example.com", "https://example.com/?key=value"]
)
def test_setup_rejects_unsafe_api_urls(url):
    with pytest.raises(ValidationError):
        settings(api_base_url=url)


@respx.mock
async def test_smtp_key_gets_actionable_error_without_network_or_key_disclosure():
    private = "xsmtpsib-" + secrets.token_urlsafe(32)
    config = settings().model_copy(update={"brevo_api_key": SecretStr(private)})
    with pytest.raises(ConnectionSetupError, match="API Keys & MCP") as error:
        await connect(config)
    assert private not in str(error.value)
    assert not respx.calls


@respx.mock
async def test_setup_understands_the_new_top_level_error_contract():
    respx.post("http://api:8000/connections/brevo").respond(
        400, json={"error_code": "brevo_sender_unverified", "message": "private upstream text"}
    )
    with pytest.raises(ConnectionSetupError, match="Add and verify this sender") as error:
        await connect(settings())
    assert "private upstream text" not in str(error.value)
