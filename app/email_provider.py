from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from pydantic import SecretStr

from app.token_protection import Purpose


@dataclass(frozen=True)
class PreparedEmail:
    secret: SecretStr
    identity: str
    renewed_secret: SecretStr | None = None


@dataclass(frozen=True)
class OutboundEmail:
    delivery_id: UUID
    sender_email: str
    recipient_email: str
    company_name: str
    markdown: str
    html: str


class EmailProvider(Protocol):
    purpose: Purpose

    async def authorize(
        self, credential: SecretStr, identity: str, sender: str
    ) -> PreparedEmail: ...

    async def send(self, prepared: PreparedEmail, message: OutboundEmail) -> str: ...
