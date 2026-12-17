import secrets
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.callback_schemas import callback_adapter, sign_callback, verify_callback


def test_signature_binds_exact_bytes_and_secret(workflow_settings):
    secret = workflow_settings.n8n_callback_secret
    body = b'{"status":"failed"}'
    signature = sign_callback(body, secret)
    assert verify_callback(body, signature, secret)
    assert not verify_callback(body + b" ", signature, secret)
    assert not verify_callback(body, signature, SecretStr(secrets.token_urlsafe(32)))
    for invalid in (None, "", signature.upper(), signature[7:], "sha256=" + "z" * 64):
        assert not verify_callback(body, invalid, secret)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "running"},
        {"report_json": {}},
        {"report_markdown": ""},
        {"report_html": "<script>bad()</script>"},
        {
            "sources": [
                {"url": "http://127.0.0.1", "title": "X", "fetched_at": "2026-12-17T12:00:00Z"}
            ]
        },
        {
            "sources": [
                {"url": "https://example.com", "title": "X", "fetched_at": "2026-12-17T12:00:00"}
            ]
        },
    ],
)
def test_callback_transport_rejects_invalid_fields(changes):
    payload = {
        "analysis_id": str(uuid4()),
        "status": "completed",
        "report_json": {"summary": "test"},
        "report_markdown": "test",
        "sources": [],
    }
    with pytest.raises(ValidationError):
        callback_adapter.validate_python(dict(payload, **changes))


def test_failure_accepts_only_known_codes_without_raw_error_text():
    payload = {"analysis_id": str(uuid4()), "status": "failed", "error_code": "llm_error"}
    assert callback_adapter.validate_python(payload).status == "failed"
    for changes in ({"error_code": "private upstream text"}, {"error_message": "private"}):
        with pytest.raises(ValidationError):
            callback_adapter.validate_python(dict(payload, **changes))
