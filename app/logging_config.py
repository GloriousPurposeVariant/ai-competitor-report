"""Structured events with a strict output allowlist; never format exception text."""

import copy
import json
import logging
import re
from contextlib import suppress
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.analysis_state import ERROR_MESSAGES as ANALYSIS_ERRORS
from app.email_errors import ERROR_MESSAGES as EMAIL_ERRORS

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
EVENTS = frozenset(
    {
        "request_completed",
        "request_failed",
        "application_started",
        "analysis_created",
        "analysis_dispatched",
        "analysis_dispatch_failed",
        "analysis_callback_ignored",
        "analysis_callback_applied",
        "analysis_expired",
        "analysis_dispatch_storage_error",
        "analysis_reaper_storage_error",
        "delivery_created",
        "delivery_sending",
        "delivery_sent",
        "delivery_failed",
        "delivery_storage_error",
        "delivery_reaper_storage_error",
        "delivery_expired",
    }
)
SENSITIVE = (
    "authorization",
    "apikey",
    "token",
    "secret",
    "password",
    "credential",
    "cookie",
    "signature",
)
ERROR_CODES = frozenset(ANALYSIS_ERRORS) | frozenset(EMAIL_ERRORS) | {"internal_error"}


def redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if any(part in re.sub(r"[^a-z]", "", str(key).lower()) for part in SENSITIVE)
            else redact(item, depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item, depth + 1) for item in value]
    return value


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> logging.LogRecord:
        safe = copy.copy(record)
        safe.__dict__ = redact(record.__dict__)
        safe.msg = (
            record.msg
            if isinstance(record.msg, str) and record.msg in EVENTS
            else "unstructured_log"
        )
        safe.args = ()
        safe.exc_info = safe.exc_text = safe.stack_info = None
        safe.request_id = request_id.get()
        return safe


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Apply even when a caller installs the formatter without the filter.
        record = SecretRedactionFilter().filter(record)
        result: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "event": record.msg,
        }
        for field in ("request_id", "analysis_id", "delivery_id"):
            with suppress(ValueError, TypeError, AttributeError):
                result[field] = str(UUID(str(getattr(record, field, None))))
        for field in ("status_code", "duration_ms", "count"):
            value = getattr(record, field, None)
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and 0 <= value < 10**12
            ):
                result[field] = value
        method = getattr(record, "method", None)
        if method in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
            result["method"] = method
        route = getattr(record, "route", None)
        if isinstance(route, str) and re.fullmatch(r"/[a-zA-Z0-9_/{}/-]{0,150}", route):
            result["route"] = route
        code = getattr(record, "error_code", None)
        if isinstance(code, str) and code in ERROR_CODES:
            result["error_code"] = code
        return json.dumps(result, allow_nan=False)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.addFilter(SecretRedactionFilter())
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    for name in ("httpx", "httpcore", "sqlalchemy.engine"):
        logging.getLogger(name).setLevel(logging.WARNING)
