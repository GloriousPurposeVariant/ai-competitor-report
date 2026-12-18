"""One public error shape built only from application-owned messages."""

from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app.email_errors import ERROR_MESSAGES


class ApiError(BaseModel):
    error_code: str
    message: str


STATUS_ERRORS = {
    400: ("invalid_request", "The request is invalid."),
    401: ("unauthorized", "Authentication is required."),
    403: ("forbidden", "This operation is not permitted."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "This HTTP method is not supported."),
    409: ("conflict", "The operation conflicts with the current resource state."),
    413: ("request_too_large", "The request is too large."),
    422: ("invalid_request", "Request validation failed."),
    429: ("rate_limited", "Too many requests. Try again later."),
    503: ("service_unavailable", "The service is not configured or is unavailable."),
}
DETAIL_ERRORS = {
    "Invalid API key": ("invalid_api_key", "Invalid API key."),
    "Authentication is not configured": (
        "auth_not_configured",
        "Authentication is not configured.",
    ),
    "Invalid callback signature": ("invalid_callback_signature", "Invalid callback signature."),
    "Callback authentication is not configured": (
        "callback_not_configured",
        "Callback authentication is not configured.",
    ),
    "Invalid callback identity or JSON": ("invalid_callback", "Invalid callback identity or JSON."),
    "Callback analysis ID does not match": (
        "callback_mismatch",
        "Callback analysis ID does not match.",
    ),
    "Analysis is not running": ("analysis_not_running", "Analysis is not running."),
    "Invalid callback result": ("invalid_callback", "Invalid callback result."),
    "Report is not ready": ("report_not_ready", "Report is not ready."),
    "Report format is unavailable": ("report_unavailable", "Report format is unavailable."),
}


def error_response(
    status: int, code: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error_code": code, "message": message},
        headers={**(headers or {}), "Cache-Control": "no-store"},
    )


async def http_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)
    code, message = STATUS_ERRORS.get(error.status_code, ("request_failed", "The request failed."))
    detail = error.detail
    if isinstance(detail, dict) and isinstance(detail.get("error_code"), str):
        if detail["error_code"] in ERROR_MESSAGES:
            code = detail["error_code"]
            message = ERROR_MESSAGES[code]
    elif isinstance(detail, str) and detail in DETAIL_ERRORS:
        code, message = DETAIL_ERRORS[detail]
    return error_response(error.status_code, code, message, error.headers)


async def invalid_request(request: Request, error: Exception) -> JSONResponse:
    # Omit rejected values, arbitrary field names, URLs and validator exception text.
    return error_response(422, *STATUS_ERRORS[422])


async def internal_error(request: Request, error: Exception) -> JSONResponse:
    return error_response(500, "internal_error", "An unexpected error occurred.")


def install_error_handlers(application: FastAPI) -> None:
    # Apply before including routers so OpenAPI's validation responses match reality.
    application.router.responses.update(
        {status: {"model": ApiError} for status in (*STATUS_ERRORS, 500)}
    )
    application.add_exception_handler(HTTPException, http_error)
    application.add_exception_handler(RequestValidationError, invalid_request)
    application.add_exception_handler(Exception, internal_error)
