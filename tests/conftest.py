import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db import create_engine, database_url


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
