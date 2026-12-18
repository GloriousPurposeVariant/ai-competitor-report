import secrets

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from app.api_errors import install_error_handlers


class Input(BaseModel):
    count: int


@pytest.fixture
async def error_client():
    application = FastAPI()
    install_error_handlers(application)
    private = secrets.token_urlsafe(32)

    @application.get("/fail/{status}")
    async def fail(status: int):
        if status == 500:
            raise RuntimeError(private)
        raise HTTPException(status, detail=private, headers={"WWW-Authenticate": "Bearer"})

    @application.get("/email")
    async def email():
        raise HTTPException(409, detail={"error_code": "email_auth_failed", "message": private})

    @application.post("/validate")
    async def validate(body: Input):
        return body

    async with AsyncClient(
        transport=ASGITransport(app=application, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        yield client, private


@pytest.mark.parametrize("status", [400, 401, 403, 404, 405, 409, 413, 422, 429, 500, 503])
async def test_errors_have_one_shape_without_echoing_details(error_client, status):
    client, private = error_client
    response = await client.get(f"/fail/{status}")
    assert response.status_code == status
    assert set(response.json()) == {"error_code", "message"}
    assert private not in response.text
    assert response.headers["cache-control"] == "no-store"
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


async def test_validation_and_unknown_routes_use_the_same_contract(error_client):
    client, private = error_client
    for method, path, body, code in [
        ("POST", "/validate", {"count": private}, "invalid_request"),
        ("GET", "/" + private, None, "not_found"),
        ("GET", "/email", None, "email_auth_failed"),
    ]:
        response = await client.request(method, path, json=body)
        assert set(response.json()) == {"error_code", "message"}
        assert response.json()["error_code"] == code
        assert private not in response.text


async def test_openapi_documents_the_actual_validation_error_shape(error_client):
    client, _ = error_client
    schema = (await client.get("/openapi.json")).json()
    response_schema = schema["paths"]["/validate"]["post"]["responses"]["422"]["content"][
        "application/json"
    ]["schema"]
    assert response_schema == {"$ref": "#/components/schemas/ApiError"}
    assert set(schema["components"]["schemas"]["ApiError"]["required"]) == {"error_code", "message"}
