import asyncio
import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select, update

from app.main import app
from app.models import EmailConnection
from app.models.customer import GmailOAuthState
from app.token_protection import open_token
from tests.test_google_client import TOKEN_URL, USERINFO_URL, token_payload


def configure_gmail():
    app.state.settings = app.state.settings.model_copy(
        update={
            "google_client_id": "demo.apps.googleusercontent.com",
            "google_client_secret": SecretStr(secrets.token_urlsafe(32)),
            "oauth_state_secret": SecretStr(secrets.token_urlsafe(32)),
            "email_token_encryption_key": SecretStr(Fernet.generate_key().decode()),
        }
    )
    return app.state.settings


def auth(key):
    return {"Authorization": "Bearer " + key}


async def start(client, key):
    response = await client.get("/connections/gmail/start", headers=auth(key))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["expires_in"] == 600
    return parse_qs(urlsplit(response.json()["authorization_url"]).query)


def mock_consent(email="a@example.com", subject="123"):
    payload = token_payload()
    tokens = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=payload))
    respx.get(USERINFO_URL).mock(
        return_value=httpx.Response(
            200, json={"sub": subject, "email": email, "email_verified": True}
        )
    )
    return payload, tokens


async def callback(client, params, **extra):
    return await client.get(
        "/oauth/google/callback",
        params={"state": params["state"][0], "code": secrets.token_urlsafe(32), **extra},
    )


@respx.mock
async def test_connection_is_encrypted_private_and_owner_scoped(authenticated_api):
    client, [(owner_a, key_a), (_, key_b)] = authenticated_api
    settings = configure_gmail()
    params = await start(client, key_a)
    payload, tokens = mock_consent()
    response = await callback(client, params)
    assert response.status_code == 200
    assert response.headers["referrer-policy"] == "no-referrer"
    connection_id = response.json()["id"]
    assert set(response.json()) == {
        "id",
        "provider",
        "sender_email",
        "status",
        "created_at",
        "updated_at",
    }
    assert payload["refresh_token"] not in response.text
    async with app.state.session_factory() as session:
        stored = await session.get(EmailConnection, UUID(connection_id))
        assert stored.customer_id == owner_a
        assert stored.google_subject == "123"
        assert stored.encrypted_refresh_token != payload["refresh_token"]
        assert (
            open_token(
                stored.encrypted_refresh_token,
                settings.email_token_encryption_key,
                owner_a,
                "gmail_refresh",
            ).get_secret_value()
            == payload["refresh_token"]
        )
        assert list(await session.scalars(select(GmailOAuthState))) == []
    form = parse_qs(tokens.calls.last.request.content.decode())
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"][0].encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert params["code_challenge"] == [challenge]
    own = await client.get("/connections", headers=auth(key_a))
    assert [item["id"] for item in own.json()] == [connection_id]
    assert (await client.get("/connections", headers=auth(key_b))).json() == []
    assert (
        await client.delete(f"/connections/{connection_id}", headers=auth(key_b))
    ).status_code == 404
    assert (await callback(client, params)).json()["detail"]["error_code"] == "oauth_invalid_state"
    assert tokens.call_count == 1
    assert (
        await client.delete(f"/connections/{connection_id}", headers=auth(key_a))
    ).status_code == 204
    async with app.state.session_factory() as session:
        stored = await session.get(EmailConnection, UUID(connection_id))
        assert stored.status == "revoked"
        assert stored.encrypted_refresh_token == ""


@respx.mock
async def test_reconnect_replaces_only_owner_connection(authenticated_api):
    client, [(_, key_a), (_, key_b)] = authenticated_api
    configure_gmail()
    mock_consent("a@example.com", "111")
    old = await callback(client, await start(client, key_a))
    mock_consent("b@example.com", "222")
    other = await callback(client, await start(client, key_b))
    mock_consent("new@example.com", "333")
    new = await callback(client, await start(client, key_a))
    assert new.status_code == 200
    own = (await client.get("/connections", headers=auth(key_a))).json()
    assert {item["id"]: item["status"] for item in own} == {
        old.json()["id"]: "revoked",
        new.json()["id"]: "active",
    }
    assert (await client.get("/connections", headers=auth(key_b))).json() == [other.json()]


@pytest.mark.parametrize("invalid", ["tampered", "expired", "superseded", "denied", "missing_code"])
@respx.mock
async def test_invalid_consent_never_calls_google(authenticated_api, invalid):
    client, [(_, key), _] = authenticated_api
    configure_gmail()
    params = await start(client, key)
    extra = {}
    expected = "oauth_invalid_state"
    if invalid == "tampered":
        params["state"][0] += "x"
    elif invalid == "expired":
        async with app.state.session_factory.begin() as session:
            await session.execute(
                update(GmailOAuthState).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
    elif invalid == "superseded":
        await start(client, key)
    elif invalid == "denied":
        extra["error"] = "access_denied"
        expected = "oauth_denied"
    else:
        extra["code"] = ""
        expected = "oauth_exchange_failed"
    response = await callback(client, params, **extra)
    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == expected
    assert len(respx.calls) == 0


@respx.mock
async def test_concurrent_replay_exchanges_code_only_once(authenticated_api):
    client, [(_, key), _] = authenticated_api
    configure_gmail()
    params = await start(client, key)
    _, route = mock_consent()
    responses = await asyncio.gather(callback(client, params), callback(client, params))
    assert sorted(response.status_code for response in responses) == [200, 400]
    assert route.call_count == 1


@pytest.mark.parametrize("field", ["scope", "refresh_token"])
@respx.mock
async def test_failed_exchange_consumes_state_without_connection(authenticated_api, field):
    client, [(_, key), _] = authenticated_api
    configure_gmail()
    params = await start(client, key)
    payload, route = mock_consent()
    payload.pop(field)
    route.mock(return_value=httpx.Response(200, json=payload))
    assert (await callback(client, params)).status_code == 400
    assert (await callback(client, params)).json()["detail"]["error_code"] == "oauth_invalid_state"
    assert (await client.get("/connections", headers=auth(key))).json() == []
    assert route.call_count == 1


async def test_missing_configuration_and_authentication(authenticated_api):
    client, [(_, key), _] = authenticated_api
    response = await client.get("/connections/gmail/start", headers=auth(key))
    assert response.status_code == 503
    for url in ("/connections", "/connections/gmail/start"):
        assert (await client.get(url)).status_code == 401
