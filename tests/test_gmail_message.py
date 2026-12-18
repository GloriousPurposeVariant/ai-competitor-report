import base64
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import pytest

from app.gmail_errors import GmailError
from app.gmail_message import build_message


def test_mime_preserves_report_and_fixed_addresses_without_header_injection():
    delivery_id = uuid4()
    raw = build_message(
        delivery_id,
        "sender@example.com",
        "recipient@example.com",
        "Acme\r\nBcc: injected@example.com – analysis",
        "# Report\nUnicode: café",
        "<h1>Report</h1><p>Unicode: café</p>",
    )
    message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    assert message["From"] == "sender@example.com"
    assert message["To"] == "recipient@example.com"
    assert message["Bcc"] is None
    assert "\r" not in message["Subject"] and "\n" not in message["Subject"]
    assert message["Message-ID"] == f"<{delivery_id}@competitor-report.local>"
    assert message.get_content_type() == "multipart/alternative"
    parts = list(message.iter_parts())
    assert [part.get_content_type() for part in parts] == ["text/plain", "text/html"]
    assert "café" in parts[0].get_content()
    assert "<h1>Report</h1>" in parts[1].get_content()


@pytest.mark.parametrize(
    ("sender", "recipient", "code"),
    [
        ("a@example.com", "A@example.com", "email_same_recipient"),
        ("a@example.com\r\nBcc: b@example.com", "b@example.com", "email_send_failed"),
        ("a@example.com", "invalid", "email_send_failed"),
    ],
)
def test_invalid_addresses_cannot_be_sent(sender, recipient, code):
    with pytest.raises(GmailError) as error:
        build_message(uuid4(), sender, recipient, "A", "report", "<p>report</p>")
    assert error.value.code == code
