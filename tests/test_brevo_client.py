import json
import secrets
from uuid import uuid4

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.brevo_client import SEND_URL, SENDERS_URL, BrevoClient
from app.brevo_provider import BrevoProvider
from app.config import Settings
from app.email_errors import EmailError
from app.email_provider import OutboundEmail
from app.email_providers import provider_for


def message():
    return OutboundEmail(
        uuid4(), "sender@example.com", "recipient@example.com", "A\r\nB", "# A", "<h1>A</h1>"
    )


def test_brevo_does_not_require_google_configuration():
    settings = Settings(
        _env_file=None, email_token_encryption_key=SecretStr(Fernet.generate_key().decode())
    )
    assert isinstance(provider_for("brevo", settings), BrevoProvider)
    with pytest.raises(EmailError) as error:
        provider_for("unknown", settings)
    assert error.value.code == "email_provider_unsupported"
    with pytest.raises(EmailError) as error:
        provider_for("brevo", Settings(_env_file=None))
    assert error.value.code == "email_not_configured"


@respx.mock
async def test_verified_sender_and_message_use_customer_key():
    key = SecretStr(secrets.token_urlsafe(48))
    sender_route = respx.get(SENDERS_URL).mock(
        return_value=httpx.Response(
            200, json={"senders": [{"id": 123, "email": "sender@example.com", "active": True}]}
        )
    )
    send_route = respx.post(SEND_URL).mock(
        return_value=httpx.Response(201, json={"messageId": "<abc@relay.example.com>"})
    )
    provider = BrevoProvider()
    prepared = await provider.authorize(key, "123", "SENDER@example.com")
    assert key.get_secret_value() not in repr(prepared)
    assert await provider.send(prepared, message()) == "<abc@relay.example.com>"
    assert sender_route.calls.last.request.headers["api-key"] == key.get_secret_value()
    assert send_route.calls.last.request.headers["api-key"] == key.get_secret_value()
    body = json.loads(send_route.calls.last.request.content)
    assert body["sender"] == {"id": 123}
    assert body["to"] == [{"email": "recipient@example.com"}]
    assert body["subject"] == "Competitive analysis: A B"
    assert body["htmlContent"] == "<h1>A</h1>" and body["textContent"] == "# A"
    assert send_route.call_count == 1


@pytest.mark.parametrize("problem", ["missing", "inactive", "identity", "malformed"])
@respx.mock
async def test_sender_must_be_verified_and_match_saved_identity(problem):
    sender = {"id": 123, "email": "sender@example.com", "active": True}
    if problem == "missing":
        sender["email"] = "other@example.com"
    elif problem == "inactive":
        sender["active"] = False
    elif problem == "malformed":
        sender["id"] = "123"
    respx.get(SENDERS_URL).mock(return_value=httpx.Response(200, json={"senders": [sender]}))
    with pytest.raises(EmailError) as error:
        await BrevoProvider().authorize(
            SecretStr(secrets.token_urlsafe(48)),
            "456" if problem == "identity" else "123",
            "sender@example.com",
        )
    assert error.value.code == {
        "identity": "email_auth_failed",
        "malformed": "email_provider_unavailable",
    }.get(problem, "email_auth_failed")
    assert len(respx.calls) == 1


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (401, {}, "email_auth_failed"),
        (403, {}, "email_auth_failed"),
        (429, {}, "email_rate_limited"),
        (400, {"code": "not_enough_credits"}, "brevo_account_unavailable"),
        (400, {"code": "account_under_validation"}, "brevo_account_unavailable"),
        (400, {}, "email_send_failed"),
        (500, {}, "email_delivery_unknown"),
        (302, {}, "email_send_failed"),
        (201, {"messageId": "bad\nid"}, "email_delivery_unknown"),
        (201, {"unexpected": "response"}, "email_delivery_unknown"),
        (201, [], "email_delivery_unknown"),
    ],
)
@respx.mock
async def test_provider_failures_are_safe_without_retries(status, payload, expected):
    route = respx.post(SEND_URL).mock(
        return_value=httpx.Response(
            status, json=payload, headers={"Location": "https://example.com"}
        )
    )
    with pytest.raises(EmailError) as error:
        await BrevoClient().send(SecretStr(secrets.token_urlsafe(48)), 123, message())
    assert error.value.code == expected
    assert route.call_count == len(respx.calls) == 1


@respx.mock
async def test_timeout_has_unknown_outcome_and_does_not_retry():
    route = respx.post(SEND_URL).mock(side_effect=httpx.ReadTimeout("private detail"))
    with pytest.raises(EmailError) as error:
        await BrevoClient().send(SecretStr(secrets.token_urlsafe(48)), 123, message())
    assert error.value.code == "email_delivery_unknown" and "private" not in str(error.value)
    assert route.call_count == 1
