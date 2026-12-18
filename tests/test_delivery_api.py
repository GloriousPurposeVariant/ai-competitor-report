import asyncio
import base64
import json
import secrets
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs
from uuid import UUID

import httpx
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy import select

from app.main import app
from app.models import Analysis, EmailConnection, EmailDelivery
from app.token_protection import seal_token
from tests.test_connections import auth, configure_gmail
from tests.test_google_client import SCOPES, SEND_URL, TOKEN_URL, USERINFO_URL


async def prepare_customer(owner, index):
    refresh = secrets.token_urlsafe(32)
    async with app.state.session_factory.begin() as session:
        analysis = Analysis(
            customer_id=owner,
            input={"company": {"name": f"Company {index}"}},
            recipient_email=f"recipient{index}@example.com",
            status="completed",
            report_markdown=f"# Report {index}",
            report_html=f"<h1>Report {index}</h1>",
        )
        connection = EmailConnection(
            customer_id=owner,
            sender_email=f"sender{index}@example.com",
            google_subject=str(index),
            encrypted_refresh_token=seal_token(
                SecretStr(refresh),
                app.state.settings.email_token_encryption_key,
                owner,
                "gmail_refresh",
            ),
        )
        session.add_all([analysis, connection])
        await session.flush()
        return analysis.id, connection.id, refresh


async def no_send(*args):
    pass


@respx.mock
async def test_a_and_b_use_distinct_tokens_senders_and_saved_recipients(authenticated_api):
    client, customers = authenticated_api
    configure_gmail()
    prepared = [
        await prepare_customer(owner, index) for index, (owner, _) in enumerate(customers, 1)
    ]
    access = [secrets.token_urlsafe(32), secrets.token_urlsafe(32)]

    def refresh_response(request):
        token = parse_qs(request.content.decode())["refresh_token"][0]
        index = [item[2] for item in prepared].index(token)
        return httpx.Response(
            200,
            json={"access_token": access[index], "token_type": "Bearer", "scope": " ".join(SCOPES)},
        )

    def identity_response(request):
        index = access.index(request.headers["Authorization"].removeprefix("Bearer ")) + 1
        return httpx.Response(
            200,
            json={"sub": str(index), "email": f"sender{index}@example.com", "email_verified": True},
        )

    respx.post(TOKEN_URL).mock(side_effect=refresh_response)
    respx.get(USERINFO_URL).mock(side_effect=identity_response)
    send = respx.post(SEND_URL).mock(
        side_effect=[
            httpx.Response(200, json={"id": "messageA"}),
            httpx.Response(200, json={"id": "messageB"}),
        ]
    )
    for index, ((_owner, key), (analysis_id, connection_id, refresh)) in enumerate(
        zip(customers, prepared, strict=True), 1
    ):
        response = await client.post(f"/analyses/{analysis_id}/deliveries", headers=auth(key))
        assert response.status_code == 202
        assert response.json()["status"] == "queued"
        listing = await client.get(f"/analyses/{analysis_id}/deliveries", headers=auth(key))
        delivery = listing.json()[0]
        assert delivery["status"] == "sent" and delivery["connection_id"] == str(connection_id)
        assert delivery["sender_email"] == f"sender{index}@example.com"
        assert delivery["recipient_email"] == f"recipient{index}@example.com"
        assert delivery["provider_message_id"] == ("messageA" if index == 1 else "messageB")
        assert refresh not in listing.text and access[index - 1] not in listing.text
        detail = await client.get(f"/analyses/{analysis_id}", headers=auth(key))
        assert detail.json()["status"] == "completed" and detail.json()["delivery_status"] == "sent"
        message = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(json.loads(send.calls[index - 1].request.content)["raw"])
        )
        assert message["From"] == f"sender{index}@example.com"
        assert message["To"] == f"recipient{index}@example.com"
    assert send.call_count == 2


@respx.mock
async def test_other_owner_and_override_fields_cannot_send(authenticated_api):
    client, [(owner, key), (_, other_key)] = authenticated_api
    configure_gmail()
    analysis_id, connection_id, _ = await prepare_customer(owner, 1)
    path = f"/analyses/{analysis_id}/deliveries"
    for method in (client.get, client.post):
        assert (await method(path, headers=auth(other_key))).status_code == 404
        assert (await method(path)).status_code == 401
    for field in ("recipient_email", "sender_email", "connection_id", "customer_id"):
        response = await client.post(path, headers=auth(key), json={field: str(connection_id)})
        assert response.status_code == 422
    assert not respx.calls


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        ("unfinished", "email_report_not_ready"),
        ("no_connection", "email_connection_required"),
        ("same_recipient", "email_same_recipient"),
    ],
)
@respx.mock
async def test_delivery_prerequisites(authenticated_api, problem, expected):
    client, [(owner, key), _] = authenticated_api
    configure_gmail()
    analysis_id, connection_id, _ = await prepare_customer(owner, 1)
    async with app.state.session_factory.begin() as session:
        analysis = await session.get(Analysis, analysis_id)
        connection = await session.get(EmailConnection, connection_id)
        if problem == "unfinished":
            analysis.status = "running"
        elif problem == "no_connection":
            connection.status = "revoked"
        else:
            analysis.recipient_email = connection.sender_email.upper()
    response = await client.post(f"/analyses/{analysis_id}/deliveries", headers=auth(key))
    assert response.status_code == 409
    assert response.json()["detail"]["error_code"] == expected
    assert not respx.calls


async def test_concurrent_post_creates_only_one_delivery(authenticated_api, monkeypatch):
    client, [(owner, key), _] = authenticated_api
    configure_gmail()
    analysis_id, _, _ = await prepare_customer(owner, 1)
    monkeypatch.setattr("app.deliveries.send_delivery", no_send)
    responses = await asyncio.gather(
        *[client.post(f"/analyses/{analysis_id}/deliveries", headers=auth(key)) for _ in range(2)]
    )
    assert sorted(response.status_code for response in responses) == [202, 409]
    async with app.state.session_factory() as session:
        assert len(list(await session.scalars(select(EmailDelivery)))) == 1


@pytest.mark.parametrize(
    ("state", "code", "expected"),
    [
        ("sending", None, "delivery_in_progress"),
        ("sent", None, "delivery_already_sent"),
        ("failed", "email_delivery_unknown", "delivery_outcome_unknown"),
        ("failed", "email_rate_limited", None),
    ],
)
async def test_retry_allowed_only_after_definite_failure(
    authenticated_api, monkeypatch, state, code, expected
):
    client, [(owner, key), _] = authenticated_api
    configure_gmail()
    analysis_id, _, _ = await prepare_customer(owner, 1)
    monkeypatch.setattr("app.deliveries.send_delivery", no_send)
    path = f"/analyses/{analysis_id}/deliveries"
    first = await client.post(path, headers=auth(key))
    async with app.state.session_factory.begin() as session:
        delivery = await session.get(EmailDelivery, UUID(first.json()["delivery_id"]))
        delivery.status = state
        delivery.error_code = code
        if state == "sent":
            delivery.provider_message_id = "messageA"
            delivery.sent_at = datetime.now(UTC)
    second = await client.post(path, headers=auth(key))
    assert second.status_code == (409 if expected else 202)
    if expected:
        assert second.json()["detail"]["error_code"] == expected
