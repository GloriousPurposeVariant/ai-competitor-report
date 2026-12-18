ERROR_MESSAGES = {
    "gmail_not_configured": "Gmail OAuth and token encryption must be configured in the backend.",
    "email_not_configured": "Email credential encryption must be configured in the backend.",
    "email_provider_unsupported": "This email provider is not supported.",
    "brevo_sender_unverified": "Add and verify this sender in the connected Brevo account.",
    "brevo_account_unavailable": "Check Brevo account activation, sending permissions and credits.",
    "oauth_invalid_state": "The connection link is invalid, expired, or already used. Start again.",
    "oauth_denied": "Google consent was not completed. Start again when ready.",
    "oauth_exchange_failed": "Google did not accept the authorization code. Start again.",
    "oauth_scope_missing": "Grant the requested Gmail send and email identity permissions.",
    "oauth_refresh_missing": "Google did not return offline access. Reconnect and grant consent.",
    "email_auth_failed": "The email connection is unavailable. Reconnect it.",
    "email_provider_unavailable": "The email provider is unavailable or its response is invalid.",
    "email_rate_limited": "The email provider limited this request. Try again later.",
    "email_send_failed": "The provider rejected the message. No successful send was recorded.",
    "email_delivery_unknown": (
        "Delivery could not be confirmed. Check the provider's sending history before resending."
    ),
    "email_dispatch_timeout": "The queued delivery did not start. It can be requested again.",
    "email_connection_required": "Connect an active email account before requesting delivery.",
    "email_report_not_ready": "A completed report is required before delivery.",
    "email_same_recipient": "The recipient must differ from the connected sender address.",
    "delivery_in_progress": "This report already has a queued or sending delivery.",
    "delivery_already_sent": "This report already has a successful delivery.",
    "delivery_outcome_unknown": (
        "A previous send has an unknown outcome. Check provider history before resending manually."
    ),
}


class EmailError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(ERROR_MESSAGES[code])
