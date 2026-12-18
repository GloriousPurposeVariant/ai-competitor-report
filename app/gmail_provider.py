from pydantic import SecretStr

from app.email_errors import EmailError
from app.email_provider import OutboundEmail, PreparedEmail
from app.gmail_config import GmailConfiguration
from app.gmail_message import build_message
from app.google_client import GoogleClient
from app.token_protection import Purpose


class GmailProvider:
    purpose: Purpose = "gmail_refresh"

    def __init__(self, config: GmailConfiguration) -> None:
        self.client = GoogleClient(config)

    async def authorize(self, credential: SecretStr, identity: str, sender: str) -> PreparedEmail:
        tokens = await self.client.refresh(credential)
        account = await self.client.identity(tokens.access_token)
        if account.sub != identity or account.email.casefold() != sender.casefold():
            raise EmailError("email_auth_failed")
        return PreparedEmail(tokens.access_token, account.sub, tokens.refresh_token)

    async def send(self, prepared: PreparedEmail, message: OutboundEmail) -> str:
        raw = build_message(
            message.delivery_id,
            message.sender_email,
            message.recipient_email,
            message.company_name,
            message.markdown,
            message.html,
        )
        return await self.client.send(prepared.secret, raw)
