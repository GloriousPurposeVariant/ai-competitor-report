import os
import secrets
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db import create_engine, database_url
from app.main import app, lifespan
from app.models import Analysis, Customer
from app.security import generate_api_key, hash_api_key


@pytest.fixture(autouse=True)
def test_environment(monkeypatch):
    # Keep pytest's capture handlers; runtime JSON logging is checked separately.
    monkeypatch.setenv("APP_ENV", "test")


@pytest.fixture
def database_settings() -> Settings:
    if not os.getenv("TEST_DB_HOST"):
        pytest.skip("run with Compose or CI PostgreSQL")
    password = os.getenv("TEST_DB_PASSWORD")
    return Settings(
        _env_file=None,
        db_host=os.environ["TEST_DB_HOST"],
        db_port=int(os.getenv("TEST_DB_PORT", "5432")),
        db_user=os.getenv("TEST_DB_USER", "competitor"),
        db_name=os.getenv("TEST_DB_NAME", "competitor"),
        db_password=SecretStr(password) if password else None,
    )


@pytest.fixture
async def schema_engine(database_settings: Settings) -> AsyncIterator[AsyncEngine]:
    # Each test owns a new schema, never public tables or another test's data.
    schema = "test_" + uuid4().hex
    admin = create_engine(database_settings)
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(
        database_url(database_settings),
        connect_args={"server_settings": {"search_path": schema}},
        poolclass=NullPool,
        hide_parameters=True,
    )
    try:
        yield engine
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.fixture
async def model_engine(schema_engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    def migrate(connection: Connection) -> None:
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

    async with schema_engine.begin() as connection:
        await connection.run_sync(migrate)
    yield schema_engine


@pytest.fixture
async def authenticated_api(
    model_engine: AsyncEngine,
    database_settings: Settings,
    workflow_settings: Settings,
) -> AsyncIterator[tuple[AsyncClient, list[tuple[UUID, str]]]]:
    pepper = SecretStr(secrets.token_urlsafe(32))
    customers = [(uuid4(), "Customer A"), (uuid4(), "Customer B")]
    keys = [(customer_id, generate_api_key(customer_id)) for customer_id, _ in customers]
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    async with factory.begin() as session:
        for (customer_id, name), (_, key) in zip(customers, keys, strict=True):
            session.add(Customer(id=customer_id, name=name, api_key_hash=hash_api_key(key, pepper)))
    async with lifespan(app):
        app.state.settings = database_settings.model_copy(
            update={
                "api_key_pepper": pepper,
                **workflow_settings.model_dump(
                    include={
                        "n8n_webhook_token",
                        "n8n_callback_secret",
                        "n8n_retry_delay_seconds",
                    }
                ),
            }
        )
        app.state.session_factory = factory
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, keys


@pytest.fixture
async def queued_analysis(model_engine: AsyncEngine):
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    owner, analysis_id = uuid4(), uuid4()
    async with factory.begin() as session:
        session.add(Customer(id=owner, name="A", api_key_hash=secrets.token_hex(32)))
        await session.flush()
        session.add(
            Analysis(
                id=analysis_id,
                customer_id=owner,
                input={"company": {"name": "A"}, "competitors": [], "priorities": []},
                recipient_email="r@example.com",
            )
        )
    return factory, analysis_id, owner


@pytest.fixture
def workflow_settings() -> Settings:
    return Settings(
        _env_file=None,
        n8n_webhook_token=SecretStr(secrets.token_urlsafe(32)),
        n8n_callback_secret=SecretStr(secrets.token_urlsafe(32)),
        n8n_retry_delay_seconds=0,
    )
