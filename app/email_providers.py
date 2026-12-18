from pydantic import SecretStr

from app.brevo_provider import BrevoProvider
from app.config import Settings
from app.email_errors import EmailError
from app.email_provider import EmailProvider
from app.gmail_config import gmail_configuration
from app.gmail_provider import GmailProvider


def encryption_key(settings: Settings) -> SecretStr:
    if settings.email_token_encryption_key is None:
        raise EmailError("email_not_configured")
    return settings.email_token_encryption_key


def provider_for(name: str, settings: Settings) -> EmailProvider:
    encryption_key(settings)
    if name == "gmail":
        return GmailProvider(gmail_configuration(settings))
    if name == "brevo":
        return BrevoProvider()
    raise EmailError("email_provider_unsupported")
