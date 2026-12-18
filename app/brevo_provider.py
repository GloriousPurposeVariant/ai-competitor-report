from pydantic import SecretStr

from app.brevo_client import BrevoClient
from app.email_errors import EmailError
from app.email_provider import OutboundEmail, PreparedEmail
from app.token_protection import Purpose


class BrevoProvider:
    purpose: Purpose = "brevo_api_key"

    def __init__(self, timeout: float = 15) -> None:
        self.client = BrevoClient(timeout)

    async def authorize(self, credential: SecretStr, identity: str, sender: str) -> PreparedEmail:
        try:
            verified = await self.client.sender(credential, sender)
        except EmailError as error:
            if error.code == "brevo_sender_unverified":
                raise EmailError("email_auth_failed") from None
            raise
        if str(verified.id) != identity:
            raise EmailError("email_auth_failed")
        return PreparedEmail(credential, identity)

    async def send(self, prepared: PreparedEmail, message: OutboundEmail) -> str:
        return await self.client.send(prepared.secret, int(prepared.identity), message)
