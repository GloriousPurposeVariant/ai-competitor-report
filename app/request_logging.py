import logging
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api_errors import error_response
from app.logging_config import request_id

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        identifier = str(uuid4())
        token = request_id.set(identifier)
        scope.setdefault("state", {})["request_id"] = identifier
        started = perf_counter()
        status, response_started, failed = 500, False, False

        async def send_response(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = identifier
                headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        except Exception:
            failed = True
            if response_started:
                # A streaming/background failure cannot replace an already sent response.
                raise
            response = error_response(500, "internal_error", "An unexpected error occurred.")
            await response(scope, receive, send_response)
        finally:
            fields = {
                "method": scope.get("method"),
                "route": getattr(scope.get("route"), "path", None),
                "status_code": status,
                "duration_ms": round((perf_counter() - started) * 1000, 2),
                "analysis_id": scope.get("path_params", {}).get("analysis_id"),
            }
            try:
                if failed or status >= 500:
                    logger.error("request_failed", extra=fields)
                else:
                    logger.info("request_completed", extra=fields)
            finally:
                request_id.reset(token)
