import asyncio
import re
from typing import Any

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    StrictInt,
    ValidationError,
)

from app.email_errors import EmailError
from app.email_provider import OutboundEmail

SENDERS_URL = "https://api.brevo.com/v3/senders"
SEND_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoSender(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    id: StrictInt = Field(gt=0)
    email: EmailStr
    active: StrictBool


class BrevoClient:
    def __init__(self, timeout: float = 15) -> None:
        self.timeout = timeout

    async def _request(
        self, key: SecretStr, *, sending: bool, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        unavailable = "email_delivery_unknown" if sending else "email_provider_unavailable"
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.timeout, follow_redirects=False, trust_env=False
                ) as client,
                asyncio.timeout(self.timeout),
            ):
                response = await client.request(
                    "POST" if sending else "GET",
                    SEND_URL if sending else SENDERS_URL,
                    headers={"api-key": key.get_secret_value(), "Accept": "application/json"},
                    json=body,
                )
        except (httpx.HTTPError, TimeoutError):
            raise EmailError(unavailable) from None
        if len(response.content) > 1024 * 1024:
            raise EmailError(unavailable)
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if response.status_code == 429:
            raise EmailError("email_rate_limited")
        if response.status_code in {401, 403} or payload.get("code") == "unauthorized":
            raise EmailError("email_auth_failed")
        code = payload.get("code")
        if isinstance(code, str) and code in {"not_enough_credits", "account_under_validation"}:
            raise EmailError("brevo_account_unavailable")
        if not 200 <= response.status_code < 300:
            if response.status_code >= 500:
                raise EmailError(unavailable)
            raise EmailError("email_send_failed" if sending else "email_provider_unavailable")
        if not payload:
            raise EmailError(unavailable)
        return payload

    async def sender(self, key: SecretStr, email: str) -> BrevoSender:
        payload = await self._request(key, sending=False)
        senders = payload.get("senders")
        if not isinstance(senders, list):
            raise EmailError("email_provider_unavailable")
        try:
            matches = [
                sender
                for item in senders
                if (sender := BrevoSender.model_validate(item)).email.casefold() == email.casefold()
            ]
        except ValidationError:
            raise EmailError("email_provider_unavailable") from None
        if len(matches) != 1 or not matches[0].active:
            raise EmailError("brevo_sender_unverified")
        return matches[0]

    async def send(self, key: SecretStr, sender_id: int, message: OutboundEmail) -> str:
        if message.sender_email.casefold() == message.recipient_email.casefold():
            raise EmailError("email_same_recipient")
        payload = await self._request(
            key,
            sending=True,
            body={
                "sender": {"id": sender_id},
                "to": [{"email": message.recipient_email}],
                "subject": "Competitive analysis: " + " ".join(message.company_name.split())[:180],
                "htmlContent": message.html,
                "textContent": message.markdown,
            },
        )
        message_id = payload.get("messageId")
        if not isinstance(message_id, str) or not re.fullmatch(
            r"[A-Za-z0-9._@<>:+/-]{1,256}", message_id
        ):
            raise EmailError("email_delivery_unknown")
        return message_id
