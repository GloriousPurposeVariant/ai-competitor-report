ERROR_MESSAGES = {
    "gmail_not_configured": "Gmail OAuth and token encryption must be configured in the backend.",
    "oauth_invalid_state": "The connection link is invalid, expired, or already used. Start again.",
    "oauth_denied": "Google consent was not completed. Start again when ready.",
    "oauth_exchange_failed": "Google did not accept the authorization code. Start again.",
    "oauth_scope_missing": "Grant the requested Gmail send and email identity permissions.",
    "oauth_refresh_missing": "Google did not return offline access. Reconnect and grant consent.",
    "email_auth_failed": "The Gmail connection is unavailable. Reconnect it.",
    "email_provider_unavailable": "Google could not be reached or returned an invalid response.",
    "email_rate_limited": "Google limited this request. Try again later.",
    "email_send_failed": "Google rejected the email. No successful delivery was recorded.",
    "email_delivery_unknown": (
        "Delivery could not be confirmed. Check the sender's Sent folder before resending."
    ),
    "email_dispatch_timeout": "The queued delivery did not start. It can be requested again.",
    "email_connection_required": "Connect an active Gmail account before requesting delivery.",
    "email_report_not_ready": "A completed report is required before delivery.",
    "email_same_recipient": "The recipient must differ from the connected sender address.",
    "delivery_in_progress": "This report already has a queued or sending delivery.",
    "delivery_already_sent": "This report already has a successful delivery.",
    "delivery_outcome_unknown": (
        "A previous send has an unknown outcome. Check Gmail before resending manually."
    ),
}


class GmailError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(ERROR_MESSAGES[code])
