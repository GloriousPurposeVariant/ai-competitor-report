import io
import json
import logging
import secrets
from uuid import uuid4

import pytest

from app.logging_config import JsonFormatter, SecretRedactionFilter, redact, request_id


@pytest.mark.parametrize(
    "name",
    [
        "Authorization",
        "api-key",
        "API_KEY",
        "refresh_token",
        "client_secret",
        "password",
        "credential",
        "Cookie",
        "X-N8N-Signature",
    ],
)
def test_recursive_redaction(name):
    value = secrets.token_urlsafe(32)
    assert redact({"nested": [{name: value}], "status": "ok"}) == {
        "nested": [{name: "[REDACTED]"}],
        "status": "ok",
    }


def test_formatter_never_serializes_private_extras_or_exception_text():
    private = secrets.token_urlsafe(32)
    output = io.StringIO()
    logger = logging.Logger("test-private")
    handler = logging.StreamHandler(output)
    handler.addFilter(SecretRedactionFilter())
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    identifier, analysis = str(uuid4()), str(uuid4())
    token = request_id.set(identifier)
    try:
        try:
            raise ValueError(private)
        except ValueError:
            logger.exception(
                "request_failed",
                extra={"analysis_id": analysis, "body": private, "api_key": private},
            )
        logger.error("Provider returned %s", private)
    finally:
        request_id.reset(token)
    assert private not in output.getvalue() and "Traceback" not in output.getvalue()
    first, second = [json.loads(line) for line in output.getvalue().splitlines()]
    assert first["request_id"] == identifier and first["analysis_id"] == analysis
    assert second["event"] == "unstructured_log"
    assert set(first) == {"timestamp", "level", "event", "request_id", "analysis_id"}


def test_invalid_context_and_unknown_error_codes_are_omitted():
    record = logging.makeLogRecord(
        {
            "msg": "request_completed",
            "analysis_id": "private",
            "error_code": "private",
            "route": "/oauth?code=private",
            "duration_ms": float("nan"),
            "status_code": 200,
        }
    )
    rendered = JsonFormatter().format(record)
    assert "private" not in rendered and "NaN" not in rendered
    assert json.loads(rendered)["status_code"] == 200
