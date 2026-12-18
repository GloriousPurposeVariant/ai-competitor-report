import json
import secrets
from uuid import UUID

import httpx
import pytest
import respx
from sqlalchemy import select

from app.brevo_client import SEND_URL, SENDERS_URL
from app.google_client import SEND_URL as GMAIL_SEND_URL
from app.main import app
from app.models import Analysis, EmailConnection
from app.token_protection import open_token
from tests.test_connections import auth, callback, configure_gmail, mock_consent, start
from tests.test_delivery_api import prepare_customer


def configure_brevo_only():
    settings = configure_gmail()
    app.state.settings = settings.model_copy(
        update={
            "google_client_id": "",
            "google_client_secret": None,
            "oauth_state_secret": None,
        }
    )


def sender_payload(index=1, active=True):
    return {"senders": [{"id": index, "email": f"sender{index}@example.com", "active": active}]}


async def connect(client, customer_key, provider_key, index=1):
    return await client.post(
        "/connections/brevo",
        headers=auth(customer_key),
        json={
            "api_key": provider_key,
            "sender_email": f"sender{index}@example.com",
        },
    )


@respx.mock
async def test_customers_can_use_gmail_and_brevo_in_the_same_backend(authenticated_api):
    client, [(owner_a, key_a), (owner_b, key_b)] = authenticated_api
    configure_gmail()
    analysis_a, _, _ = await prepare_customer(owner_a, 1)
    analysis_b, _, _ = await prepare_customer(owner_b, 2)
    mock_consent("sender1@example.com", "1")
    gmail = await callback(client, await start(client, key_a))
    assert gmail.status_code == 200
    respx.get(SENDERS_URL).mock(return_value=httpx.Response(200, json=sender_payload(2)))
    assert (await connect(client, key_b, secrets.token_urlsafe(48), 2)).status_code == 201
    google_send = respx.post(GMAIL_SEND_URL).mock(
        return_value=httpx.Response(200, json={"id": "gmail123"})
    )
    brevo_send = respx.post(SEND_URL).mock(
        return_value=httpx.Response(201, json={"messageId": "<brevo@example.com>"})
    )
    for key, analysis_id, message_id in [
        (key_a, analysis_a, "gmail123"),
        (key_b, analysis_b, "<brevo@example.com>"),
    ]:
        path = f"/analyses/{analysis_id}/deliveries"
        assert (await client.post(path, headers=auth(key))).status_code == 202
        delivery = (await client.get(path, headers=auth(key))).json()[0]
        assert delivery["status"] == "sent" and delivery["provider_message_id"] == message_id
    assert google_send.call_count == brevo_send.call_count == 1


@respx.mock
async def test_brevo_a_and_b_use_their_own_encrypted_keys_and_senders(authenticated_api):
    client, customers = authenticated_api
    configure_brevo_only()
    provider_keys = [secrets.token_urlsafe(48), secrets.token_urlsafe(48)]

    def verify_sender(request):
        index = provider_keys.index(request.headers["api-key"]) + 1
        return httpx.Response(200, json=sender_payload(index))

    respx.get(SENDERS_URL).mock(side_effect=verify_sender)
    sending = respx.post(SEND_URL).mock(
        return_value=httpx.Response(201, json={"messageId": "<accepted@brevo.example.com>"})
    )
    for index, ((owner, customer_key), provider_key) in enumerate(
        zip(customers, provider_keys, strict=True), 1
    ):
        analysis_id, old_id, _ = await prepare_customer(owner, index)
        connection = await connect(client, customer_key, provider_key, index)
        assert connection.status_code == 201
        assert connection.json()["provider"] == "brevo"
        assert "credential" not in connection.text and provider_key not in connection.text
        assert connection.headers["cache-control"] == "no-store"
        async with app.state.session_factory() as session:
            stored = await session.get(EmailConnection, UUID(connection.json()["id"]))
            assert stored.customer_id == owner and stored.provider_identity == str(index)
            assert (
                open_token(
                    stored.encrypted_credential,
                    app.state.settings.email_token_encryption_key,
                    owner,
                    "brevo_api_key",
                ).get_secret_value()
                == provider_key
            )
            old = await session.get(EmailConnection, old_id)
            assert old.status == "revoked" and old.encrypted_credential == ""
        path = f"/analyses/{analysis_id}/deliveries"
        other_key = customers[1 if index == 1 else 0][1]
        assert (await client.post(path, headers=auth(other_key))).status_code == 404
        assert (await client.get(path, headers=auth(other_key))).status_code == 404
        assert (await client.post(path, headers=auth(customer_key))).status_code == 202
        delivery = (await client.get(path, headers=auth(customer_key))).json()[0]
        assert delivery["status"] == "sent"
        assert delivery["provider_message_id"] == "<accepted@brevo.example.com>"
        assert delivery["sender_email"] == f"sender{index}@example.com"
        assert delivery["recipient_email"] == f"recipient{index}@example.com"
        sent = sending.calls[index - 1].request
        assert sent.headers["api-key"] == provider_key
        body = json.loads(sent.content)
        assert body["sender"] == {"id": index}
        assert body["to"] == [{"email": f"recipient{index}@example.com"}]
    assert sending.call_count == 2
    assert all("brevo.com" in str(call.request.url) for call in respx.calls)


@respx.mock
async def test_switch_to_brevo_invalidates_unused_oauth_but_preserves_other_owner(
    authenticated_api,
):
    client, [(owner, key), (other, other_key)] = authenticated_api
    configure_gmail()
    await prepare_customer(owner, 1)
    _, other_connection_id, _ = await prepare_customer(other, 2)
    pending = await start(client, key)
    respx.get(SENDERS_URL).mock(return_value=httpx.Response(200, json=sender_payload()))
    connected = await connect(client, key, secrets.token_urlsafe(48))
    assert connected.status_code == 201
    assert (await callback(client, pending)).json()["detail"]["error_code"] == "oauth_invalid_state"
    other_connections = (await client.get("/connections", headers=auth(other_key))).json()
    assert len(other_connections) == 1
    assert other_connections[0]["id"] == str(other_connection_id)
    assert other_connections[0]["status"] == "active"
    path = "/connections/" + connected.json()["id"]
    assert (await client.delete(path, headers=auth(other_key))).status_code == 404
    assert (await client.delete(path, headers=auth(key))).status_code == 204
    async with app.state.session_factory() as session:
        connection = await session.get(EmailConnection, UUID(connected.json()["id"]))
        assert connection.status == "revoked" and connection.encrypted_credential == ""


@pytest.mark.parametrize(
    "problem", ["invalid_key", "inactive_sender", "foreign_sender", "missing_encryption"]
)
@respx.mock
async def test_failed_brevo_setup_does_not_replace_working_connection(authenticated_api, problem):
    client, [(owner, key), _] = authenticated_api
    configure_brevo_only()
    _, previous_id, _ = await prepare_customer(owner, 1)
    provider_key = secrets.token_urlsafe(48)
    if problem == "missing_encryption":
        app.state.settings.email_token_encryption_key = None
    else:
        respx.get(SENDERS_URL).mock(
            return_value=httpx.Response(
                401 if problem == "invalid_key" else 200,
                json=sender_payload(
                    2 if problem == "foreign_sender" else 1, active=problem != "inactive_sender"
                ),
            )
        )
    response = await connect(client, key, provider_key)
    assert response.status_code == (503 if problem == "missing_encryption" else 400)
    assert provider_key not in response.text
    async with app.state.session_factory() as session:
        previous = await session.get(EmailConnection, previous_id)
        assert previous.status == "active"
        assert len(list(await session.scalars(select(EmailConnection)))) == 1


@respx.mock
async def test_brevo_connection_rejects_spoofed_identity_and_secret_echo(authenticated_api):
    client, [(_, key), (other, _)] = authenticated_api
    configure_brevo_only()
    provider_key = secrets.token_urlsafe(48)
    response = await client.post(
        "/connections/brevo",
        headers=auth(key),
        json={
            "api_key": provider_key,
            "sender_email": "sender1@example.com",
            "customer_id": str(other),
        },
    )
    assert response.status_code == 422 and provider_key not in response.text
    assert (
        await client.post(
            "/connections/brevo",
            json={"api_key": provider_key, "sender_email": "sender1@example.com"},
        )
    ).status_code == 401
    assert not respx.calls


@pytest.mark.parametrize(
    ("failure", "expected"),
    [("revoked", "email_auth_failed"), ("server", "email_delivery_unknown")],
)
@respx.mock
async def test_brevo_delivery_failure_never_falls_back_to_gmail(
    authenticated_api, failure, expected
):
    client, [(owner, key), _] = authenticated_api
    configure_brevo_only()
    analysis_id, _, _ = await prepare_customer(owner, 1)
    sender_route = respx.get(SENDERS_URL).mock(
        return_value=httpx.Response(200, json=sender_payload())
    )
    connected = await connect(client, key, secrets.token_urlsafe(48))
    send = respx.post(SEND_URL).mock(
        return_value=httpx.Response(500, json={"message": "private error"})
    )
    if failure == "revoked":
        sender_route.mock(return_value=httpx.Response(401, json={"message": "private error"}))
    path = f"/analyses/{analysis_id}/deliveries"
    assert (await client.post(path, headers=auth(key))).status_code == 202
    delivery = (await client.get(path, headers=auth(key))).json()[0]
    assert delivery["status"] == "failed" and delivery["error_code"] == expected
    assert delivery["provider_message_id"] is None and delivery["sent_at"] is None
    assert "private" not in delivery["error_message"]
    async with app.state.session_factory() as session:
        assert (await session.get(Analysis, analysis_id)).status == "completed"
        connection = await session.get(EmailConnection, UUID(connected.json()["id"]))
        assert connection.status == ("error" if failure == "revoked" else "active")
    assert send.call_count == (0 if failure == "revoked" else 1)
    assert all("brevo.com" in str(call.request.url) for call in respx.calls)
