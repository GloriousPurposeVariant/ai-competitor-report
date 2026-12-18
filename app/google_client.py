import asyncio
import re
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StrictBool, ValidationError

from app.gmail_config import GmailConfiguration
from app.gmail_errors import GmailError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ("openid", "email", SEND_SCOPE)
Operation = Literal["exchange", "refresh", "identity", "send"]


class GoogleTokens(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: SecretStr = Field(min_length=1, max_length=8192)
    token_type: Literal["Bearer"]
    refresh_token: SecretStr | None = Field(default=None, min_length=1, max_length=8192)
    scope: str | None = Field(default=None, max_length=4096)


class GoogleIdentity(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    sub: str = Field(min_length=1, max_length=255, pattern=r"^[a-zA-Z0-9_-]+$")
    email: EmailStr
    email_verified: StrictBool


def authorization_url(config: GmailConfiguration, state: str, challenge: str) -> str:
    return (
        AUTH_URL
        + "?"
        + urlencode(
            {
                "client_id": config.client_id,
                "redirect_uri": config.redirect_uri,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "access_type": "offline",
                "prompt": "consent select_account",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )


def _failure(status: int, body: dict[str, Any], operation: Operation) -> GmailError:
    error = body.get("error")
    reasons = (
        {
            item.get("reason")
            for item in error.get("errors", [])
            if isinstance(item, dict) and isinstance(item.get("reason"), str)
        }
        if isinstance(error, dict) and isinstance(error.get("errors"), list)
        else set()
    )
    if status == 429 or reasons & {
        "rateLimitExceeded",
        "userRateLimitExceeded",
        "dailyLimitExceeded",
    }:
        return GmailError("email_rate_limited")
    if error == "invalid_client":
        return GmailError("gmail_not_configured")
    if operation == "exchange" and status == 400:
        return GmailError("oauth_exchange_failed")
    if status in {401, 403} or error == "invalid_grant":
        return GmailError("email_auth_failed")
    if operation == "send":
        return GmailError("email_delivery_unknown" if status >= 500 else "email_send_failed")
    return GmailError("email_provider_unavailable")


class GoogleClient:
    def __init__(self, config: GmailConfiguration) -> None:
        self.config = config

    async def _request(
        self,
        operation: Operation,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        token: SecretStr | None = None,
        body: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        unavailable = (
            "email_delivery_unknown" if operation == "send" else "email_provider_unavailable"
        )
        headers = {"Authorization": "Bearer " + token.get_secret_value()} if token else {}
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.config.timeout, follow_redirects=False, trust_env=False
                ) as client,
                asyncio.timeout(self.config.timeout),
            ):
                response = await client.request(method, url, data=data, headers=headers, json=body)
        except (httpx.HTTPError, TimeoutError):
            raise GmailError(unavailable) from None
        if len(response.content) > 65536:
            raise GmailError(unavailable)
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if not 200 <= response.status_code < 300:
            raise _failure(response.status_code, payload, operation)
        if not payload:
            raise GmailError(unavailable)
        return payload

    async def exchange(self, code: SecretStr, verifier: SecretStr) -> GoogleTokens:
        payload = await self._request(
            "exchange",
            "POST",
            TOKEN_URL,
            data={
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret.get_secret_value(),
                "redirect_uri": self.config.redirect_uri,
                "grant_type": "authorization_code",
                "code": code.get_secret_value(),
                "code_verifier": verifier.get_secret_value(),
            },
        )
        tokens = self._tokens(payload)
        scopes = set((tokens.scope or "").split())
        if not {"openid", SEND_SCOPE} <= scopes or not scopes & {
            "email",
            "https://www.googleapis.com/auth/userinfo.email",
        }:
            raise GmailError("oauth_scope_missing")
        if tokens.refresh_token is None:
            raise GmailError("oauth_refresh_missing")
        return tokens

    async def refresh(self, refresh_token: SecretStr) -> GoogleTokens:
        payload = await self._request(
            "refresh",
            "POST",
            TOKEN_URL,
            data={
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret.get_secret_value(),
                "grant_type": "refresh_token",
                "refresh_token": refresh_token.get_secret_value(),
            },
        )
        tokens = self._tokens(payload)
        if tokens.scope is not None and SEND_SCOPE not in tokens.scope.split():
            raise GmailError("email_auth_failed")
        return tokens

    @staticmethod
    def _tokens(payload: dict[str, Any]) -> GoogleTokens:
        try:
            return GoogleTokens.model_validate(payload)
        except ValidationError:
            raise GmailError("email_provider_unavailable") from None

    async def identity(self, token: SecretStr) -> GoogleIdentity:
        payload = await self._request("identity", "GET", USERINFO_URL, token=token)
        try:
            identity = GoogleIdentity.model_validate(payload)
        except ValidationError:
            raise GmailError("email_auth_failed") from None
        if not identity.email_verified:
            raise GmailError("email_auth_failed")
        return identity

    async def send(self, token: SecretStr, raw: str) -> str:
        payload = await self._request("send", "POST", SEND_URL, token=token, body={"raw": raw})
        message_id = payload.get("id")
        if not isinstance(message_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", message_id):
            raise GmailError("email_delivery_unknown")
        return message_id
