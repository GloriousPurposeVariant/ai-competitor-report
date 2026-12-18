import asyncio
import io
import json
import logging
import secrets
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse

from app.api_errors import install_error_handlers
from app.logging_config import JsonFormatter, request_id
from app.request_logging import RequestLoggingMiddleware


@pytest.fixture
async def logged_api():
    application = FastAPI()
    install_error_handlers(application)
    application.add_middleware(RequestLoggingMiddleware)
    secret = secrets.token_urlsafe(32)
    seen = []

    @application.get("/work")
    async def work():
        await asyncio.sleep(0)
        current = request_id.get()
        return JSONResponse(
            {"request_id": current},
            background=BackgroundTask(lambda: seen.append(request_id.get())),
        )

    @application.get("/fail")
    async def fail():
        raise RuntimeError(secret)

    output = io.StringIO()
    logger = logging.getLogger("app.request_logging")
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://test"
        ) as client:
            yield client, output, secret, seen
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)


async def test_concurrent_requests_have_unique_ids_preserved_in_background_work(logged_api):
    client, output, secret, seen = logged_api
    responses = await asyncio.gather(
        *[client.get("/work", headers={"X-Request-ID": secret}) for _ in range(12)]
    )
    identifiers = {response.headers["x-request-id"] for response in responses}
    assert len(identifiers) == 12
    assert set(seen) == identifiers
    for response in responses:
        assert str(UUID(response.headers["x-request-id"])) == response.json()["request_id"]
    assert {
        json.loads(line)["request_id"] for line in output.getvalue().splitlines()
    } == identifiers
    assert request_id.get() is None and secret not in output.getvalue()


async def test_unhandled_errors_and_unknown_urls_do_not_leak_inputs(logged_api):
    client, output, secret, _ = logged_api
    failed = await client.get(
        "/fail", params={"code": secret}, headers={"Authorization": "Bearer " + secret}
    )
    missing = await client.get("/" + secret, params={"token": secret})
    assert failed.status_code == 500
    assert failed.json() == {
        "error_code": "internal_error",
        "message": "An unexpected error occurred.",
    }
    assert missing.status_code == 404
    for response in [failed, missing]:
        assert response.headers["x-request-id"]
        assert response.headers["cache-control"] == "no-store"
        assert secret not in response.text
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    assert lines[0]["event"] == "request_failed" and lines[0]["route"] == "/fail"
    assert "route" not in lines[1]
    assert secret not in output.getvalue()
