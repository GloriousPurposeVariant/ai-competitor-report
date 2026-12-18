"""Compatibility names for the Gmail adapter's shared email error contract."""

from app.email_errors import ERROR_MESSAGES as ERROR_MESSAGES
from app.email_errors import EmailError as GmailError

__all__ = ["ERROR_MESSAGES", "GmailError"]
