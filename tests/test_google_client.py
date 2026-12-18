import secrets
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.config import Settings
from app.gmail_config import gmail_configuration
from app.gmail_errors import GmailError
from app.google_client import (
    SCOPES,
    SEND_URL,
    TOKEN_URL,
    USERINFO_URL,
    GoogleClient,
    authorization_url,
)


@pytest.fixture
def google():
    settings = Settings(
        _env_file=None,
        google_client_id="demo.apps.googleusercontent.com",
        google_client_secret=SecretStr(secrets.token_urlsafe(32)),
        oauth_state_secret=SecretStr(secrets.token_urlsafe(32)),
        email_token_encryption_key=SecretStr(Fernet.generate_key().decode()),
    )
    return GoogleClient(gmail_configuration(settings))


def token_payload():
    return {
        "access_token": secrets.token_urlsafe(32),
        "refresh_token": secrets.token_urlsafe(32),
        "token_type": "Bearer",
        "scope": " ".join(SCOPES),
    }


def test_configuration_and_authorization(google):
    with pytest.raises(GmailError, match="configured"):
        gmail_configuration(Settings(_env_file=None))
    params = parse_qs(urlsplit(authorization_url(google.config, "state", "challenge")).query)
    assert params["scope"] == [" ".join(SCOPES)]
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent select_account"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["state"] == ["state"]
    assert google.config.client_secret.get_secret_value() not in repr(google.config)


@respx.mock
async def test_exchange_refresh_identity_and_send(google):
    payload = token_payload()
    token_route = respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=payload))
    code, verifier = SecretStr(secrets.token_urlsafe(32)), SecretStr(secrets.token_urlsafe(64))
    tokens = await google.exchange(code, verifier)
    form = parse_qs(token_route.calls.last.request.content.decode())
    assert form["code"] == [code.get_secret_value()]
    assert form["code_verifier"] == [verifier.get_secret_value()]
    assert form["redirect_uri"] == [google.config.redirect_uri]
    assert payload["access_token"] not in repr(tokens)
    assert payload["refresh_token"] not in repr(tokens)
    await google.refresh(tokens.refresh_token)
    form = parse_qs(token_route.calls.last.request.content.decode())
    assert form["grant_type"] == ["refresh_token"]
    assert form["refresh_token"] == [payload["refresh_token"]]
    identity_route = respx.get(USERINFO_URL).mock(
        return_value=httpx.Response(
            200, json={"sub": "123", "email": "a@example.com", "email_verified": True}
        )
    )
    assert (await google.identity(tokens.access_token)).email == "a@example.com"
    assert identity_route.calls.last.request.headers["Authorization"] == (
        "Bearer " + payload["access_token"]
    )
    send_route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={"id": "abc123"}))
    assert await google.send(tokens.access_token, "encoded-mime") == "abc123"
    assert send_route.call_count == 1


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("scope", "openid email", "oauth_scope_missing"),
        ("refresh_token", None, "oauth_refresh_missing"),
        ("access_token", None, "email_provider_unavailable"),
        ("token_type", "wrong", "email_provider_unavailable"),
    ],
)
@respx.mock
async def test_exchange_rejects_incomplete_credentials(google, field, value, expected):
    payload = token_payload()
    payload[field] = value
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=payload))
    with pytest.raises(GmailError) as error:
        await google.exchange(SecretStr(secrets.token_urlsafe(32)), SecretStr("verifier"))
    assert error.value.code == expected
    assert (
        payload.get("refresh_token") not in str(error.value)
        if payload.get("refresh_token")
        else True
    )


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, {"error": "invalid_token"}, "email_auth_failed"),
        (429, {}, "email_rate_limited"),
        (403, {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}, "email_rate_limited"),
        (500, {}, "email_delivery_unknown"),
        (400, {}, "email_send_failed"),
        (302, {}, "email_send_failed"),
        (200, {"unexpected": "response"}, "email_delivery_unknown"),
        (200, {"id": "bad\nidentifier"}, "email_delivery_unknown"),
        (200, [], "email_delivery_unknown"),
    ],
)
@respx.mock
async def test_send_errors_are_safe_and_never_retried(google, status, body, expected):
    route = respx.post(SEND_URL).mock(
        return_value=httpx.Response(status, json=body, headers={"Location": "https://example.com"})
    )
    with pytest.raises(GmailError) as error:
        await google.send(SecretStr(secrets.token_urlsafe(32)), "raw")
    assert error.value.code == expected
    assert route.call_count == 1
    assert len(respx.calls) == 1


@respx.mock
async def test_send_timeout_is_unknown_and_refresh_revocation_is_auth_error(google):
    route = respx.post(SEND_URL).mock(side_effect=httpx.ReadTimeout("private provider detail"))
    with pytest.raises(GmailError) as error:
        await google.send(SecretStr(secrets.token_urlsafe(32)), "raw")
    assert error.value.code == "email_delivery_unknown"
    assert "private" not in str(error.value)
    assert route.call_count == 1
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(GmailError) as error:
        await google.refresh(SecretStr(secrets.token_urlsafe(32)))
    assert error.value.code == "email_auth_failed"


@pytest.mark.parametrize("verified", [False, "true", None])
@respx.mock
async def test_identity_requires_verified_email(google, verified):
    respx.get(USERINFO_URL).mock(
        return_value=httpx.Response(
            200, json={"sub": "123", "email": "a@example.com", "email_verified": verified}
        )
    )
    with pytest.raises(GmailError) as error:
        await google.identity(SecretStr(secrets.token_urlsafe(32)))
    assert error.value.code == "email_auth_failed"
