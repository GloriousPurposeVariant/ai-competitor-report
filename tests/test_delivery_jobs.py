import asyncio
import base64
import json
import secrets
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

from app.config import Settings
from app.delivery_jobs import send_delivery
from app.google_client import SEND_URL, TOKEN_URL, USERINFO_URL
from app.models import Analysis, EmailConnection, EmailDelivery
from app.token_protection import open_token, seal_token
from tests.test_delivery_state import add_delivery
from tests.test_google_client import token_payload


@pytest.fixture
async def ready_delivery(queued_analysis):
    factory, analysis_id, owner = queued_analysis
    delivery_id = await add_delivery(factory, analysis_id, owner)
    settings = Settings(
        _env_file=None,
        google_client_id="demo.apps.googleusercontent.com",
        google_client_secret=SecretStr(secrets.token_urlsafe(32)),
        oauth_state_secret=SecretStr(secrets.token_urlsafe(32)),
        email_token_encryption_key=SecretStr(Fernet.generate_key().decode()),
    )
    refresh = SecretStr(secrets.token_urlsafe(32))
    async with factory.begin() as session:
        analysis = await session.get(Analysis, analysis_id)
        analysis.status = "completed"
        analysis.report_markdown = "# A report"
        analysis.report_html = "<h1>A report</h1>"
        connection = await session.scalar(select(EmailConnection))
        connection.google_subject = "123"
        connection.encrypted_refresh_token = seal_token(
            refresh, settings.email_token_encryption_key, owner, "gmail_refresh"
        )
    return factory, settings, delivery_id, owner, refresh


def mock_delivery():
    payload = token_payload()
    payload.pop("refresh_token")
    token_route = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=payload))
    identity_route = respx.get(USERINFO_URL).mock(
        return_value=httpx.Response(
            200, json={"sub": "123", "email": "sender@example.com", "email_verified": True}
        )
    )
    send_route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={"id": "abc123"}))
    return payload, token_route, identity_route, send_route


@respx.mock
async def test_worker_claims_once_sends_saved_report_and_records_evidence(ready_delivery):
    factory, settings, delivery_id, owner, refresh = ready_delivery
    payload, token_route, _, send_route = mock_delivery()
    await send_delivery(factory, settings, delivery_id, uuid4())
    assert not token_route.called
    await asyncio.gather(*[send_delivery(factory, settings, delivery_id, owner) for _ in range(2)])
    assert token_route.call_count == send_route.call_count == 1
    assert parse_qs(token_route.calls.last.request.content.decode())["refresh_token"] == [
        refresh.get_secret_value()
    ]
    request = send_route.calls.last.request
    assert request.headers["Authorization"] == "Bearer " + payload["access_token"]
    message = BytesParser(policy=policy.default).parsebytes(
        base64.urlsafe_b64decode(json.loads(request.content)["raw"])
    )
    assert message["From"] == "sender@example.com"
    assert message["To"] == "r@example.com"
    assert "<h1>A report</h1>" in message.get_body(preferencelist=("html",)).get_content()
    async with factory() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        assert delivery.status == "sent"
        assert delivery.provider_message_id == "abc123"
        assert delivery.sent_at and delivery.finished_at and delivery.started_at
        assert (await session.scalar(select(Analysis.status))) == "completed"
    await send_delivery(factory, settings, delivery_id, owner)
    assert send_route.call_count == 1


@pytest.mark.parametrize(
    "problem", ["invalid_grant", "identity", "ciphertext", "revoked", "send_auth"]
)
@respx.mock
async def test_auth_failure_never_changes_completed_analysis(ready_delivery, problem):
    factory, settings, delivery_id, owner, _ = ready_delivery
    _, token_route, identity_route, send_route = mock_delivery()
    if problem == "invalid_grant":
        token_route.mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    elif problem == "identity":
        identity_route.mock(
            return_value=httpx.Response(
                200, json={"sub": "other", "email": "other@example.com", "email_verified": True}
            )
        )
    elif problem == "send_auth":
        send_route.mock(return_value=httpx.Response(401, json={"error": "invalid_token"}))
    else:
        async with factory.begin() as session:
            connection = await session.scalar(select(EmailConnection))
            if problem == "revoked":
                connection.status = "revoked"
            else:
                connection.encrypted_refresh_token = "corrupt"
    await send_delivery(factory, settings, delivery_id, owner)
    async with factory() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        assert delivery.status == "failed" and delivery.error_code == "email_auth_failed"
        assert delivery.provider_message_id is None and delivery.sent_at is None
        assert (await session.scalar(select(Analysis.status))) == "completed"
        connection = await session.scalar(select(EmailConnection))
        assert connection.status == ("revoked" if problem == "revoked" else "error")
        if problem != "revoked":
            assert connection.encrypted_refresh_token == ""
    assert send_route.call_count == (1 if problem == "send_auth" else 0)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(429, "email_rate_limited"), (500, "email_delivery_unknown"), (400, "email_send_failed")],
)
@respx.mock
async def test_send_failure_is_terminal_and_not_retried(ready_delivery, status, expected):
    factory, settings, delivery_id, owner, _ = ready_delivery
    _, _, _, send_route = mock_delivery()
    send_route.mock(return_value=httpx.Response(status, json={"error": "private provider message"}))
    await send_delivery(factory, settings, delivery_id, owner)
    await send_delivery(factory, settings, delivery_id, owner)
    assert send_route.call_count == 1
    async with factory() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        assert delivery.status == "failed" and delivery.error_code == expected
        assert "private" not in delivery.error_message
        assert delivery.provider_message_id is None and delivery.sent_at is None
        assert (await session.scalar(select(EmailConnection.status))) == "active"


@respx.mock
async def test_rotated_refresh_token_stays_encrypted(ready_delivery):
    factory, settings, delivery_id, owner, _ = ready_delivery
    payload, token_route, _, _ = mock_delivery()
    rotated = secrets.token_urlsafe(32)
    token_route.mock(return_value=httpx.Response(200, json={**payload, "refresh_token": rotated}))
    await send_delivery(factory, settings, delivery_id, owner)
    async with factory() as session:
        ciphertext = await session.scalar(select(EmailConnection.encrypted_refresh_token))
        assert ciphertext != rotated
        assert (
            open_token(
                ciphertext, settings.email_token_encryption_key, owner, "gmail_refresh"
            ).get_secret_value()
            == rotated
        )


@respx.mock
async def test_stale_auth_failure_does_not_erase_a_rotated_credential(ready_delivery):
    factory, settings, delivery_id, owner, _ = ready_delivery
    _, token_route, _, send_route = mock_delivery()
    replacement = seal_token(
        SecretStr(secrets.token_urlsafe(32)),
        settings.email_token_encryption_key,
        owner,
        "gmail_refresh",
    )

    async def rotate_before_failure(request):
        async with factory.begin() as session:
            connection = await session.scalar(select(EmailConnection))
            connection.encrypted_refresh_token = replacement
        return httpx.Response(400, json={"error": "invalid_grant"})

    token_route.mock(side_effect=rotate_before_failure)
    await send_delivery(factory, settings, delivery_id, owner)
    async with factory() as session:
        connection = await session.scalar(select(EmailConnection))
        assert connection.status == "active" and connection.encrypted_refresh_token == replacement
    assert not send_route.called
