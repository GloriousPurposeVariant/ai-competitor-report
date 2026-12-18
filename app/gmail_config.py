from dataclasses import dataclass

from pydantic import SecretStr

from app.config import Settings
from app.gmail_errors import GmailError


@dataclass(frozen=True)
class GmailConfiguration:
    client_id: str
    client_secret: SecretStr
    redirect_uri: str
    state_secret: SecretStr
    encryption_key: SecretStr
    timeout: float


def gmail_configuration(settings: Settings) -> GmailConfiguration:
    if (
        not settings.google_client_id.strip()
        or settings.google_client_secret is None
        or settings.oauth_state_secret is None
        or settings.email_token_encryption_key is None
    ):
        raise GmailError("gmail_not_configured")
    return GmailConfiguration(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=str(settings.google_redirect_uri),
        state_secret=settings.oauth_state_secret,
        encryption_key=settings.email_token_encryption_key,
        timeout=settings.gmail_request_timeout_seconds,
    )
