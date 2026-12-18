import base64
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime
from uuid import UUID

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.gmail_errors import GmailError


def build_message(
    delivery_id: UUID,
    sender: str,
    recipient: str,
    company_name: str,
    markdown: str,
    html: str,
) -> str:
    try:
        addresses = TypeAdapter(EmailStr)
        sender = str(addresses.validate_python(sender))
        recipient = str(addresses.validate_python(recipient))
    except ValidationError:
        raise GmailError("email_send_failed") from None
    if sender.casefold() == recipient.casefold():
        raise GmailError("email_same_recipient")
    message = EmailMessage(policy=SMTP)
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = "Competitive analysis: " + " ".join(company_name.split())[:180]
    message["Date"] = format_datetime(datetime.now(UTC))
    # Correlation only: Gmail does not promise deduplication by Message-ID.
    message["Message-ID"] = f"<{delivery_id}@competitor-report.local>"
    message.set_content(markdown)
    message.add_alternative(html, subtype="html")
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
