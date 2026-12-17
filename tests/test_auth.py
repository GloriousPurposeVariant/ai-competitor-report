import secrets
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.config import Settings
from app.main import app, lifespan
from app.models import Customer
from app.security import generate_api_key, hash_api_key


@pytest.fixture
async def authenticated_api(
    model_engine: AsyncEngine,
    database_settings: Settings,
) -> AsyncIterator[tuple[AsyncClient, list[tuple[UUID, str]]]]:
    pepper = SecretStr(secrets.token_urlsafe(32))
    customers = [(uuid4(), "Customer A"), (uuid4(), "Customer B")]
    keys = [(customer_id, generate_api_key(customer_id)) for customer_id, _ in customers]
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    async with factory.begin() as session:
        for (customer_id, name), (_, key) in zip(customers, keys, strict=True):
            session.add(Customer(id=customer_id, name=name, api_key_hash=hash_api_key(key, pepper)))
    async with lifespan(app):
        app.state.settings = database_settings.model_copy(update={"api_key_pepper": pepper})
        app.state.session_factory = factory
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, keys


async def test_customer_identity_comes_only_from_key(
    authenticated_api: tuple[AsyncClient, list[tuple[UUID, str]]],
) -> None:
    client, keys = authenticated_api
    for index, (customer_id, key) in enumerate(keys):
        other_id = keys[1 - index][0]
        response = await client.request(
            "GET",
            "/me",
            headers={"Authorization": f"Bearer {key}"},
            params={"customer_id": str(other_id)},
            json={"customer_id": str(other_id)},
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(customer_id)
        assert response.json()["name"] == ["Customer A", "Customer B"][index]
        assert set(response.json()) == {"id", "name", "created_at"}


@pytest.mark.parametrize("case", ["missing", "malformed", "basic", "unknown", "wrong_secret"])
async def test_invalid_keys_return_the_same_401(
    authenticated_api: tuple[AsyncClient, list[tuple[UUID, str]]],
    case: str,
) -> None:
    client, keys = authenticated_api
    credential = {
        "missing": None,
        "malformed": "Bearer malformed",
        "basic": "Basic " + secrets.token_urlsafe(32),
        "unknown": "Bearer " + generate_api_key(uuid4()),
        "wrong_secret": "Bearer " + generate_api_key(keys[0][0]),
    }[case]
    response = await client.get("/me", headers={"Authorization": credential} if credential else {})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid API key"}
    assert response.headers["www-authenticate"] == "Bearer"


async def test_missing_pepper_fails_closed(
    authenticated_api: tuple[AsyncClient, list[tuple[UUID, str]]],
) -> None:
    client, keys = authenticated_api
    app.state.settings = app.state.settings.model_copy(update={"api_key_pepper": None})
    response = await client.get("/me", headers={"Authorization": f"Bearer {keys[0][1]}"})
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is not configured"}
