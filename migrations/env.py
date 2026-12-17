import asyncio

from alembic import context
from sqlalchemy import Connection

import app.models  # noqa: F401 - register mapped tables for autogeneration
from app.config import Settings
from app.db import Base, create_engine, database_url


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_engine(Settings())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=database_url(Settings()), target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
elif connection := context.config.attributes.get("connection"):
    # Tests and maintenance callers may provide their existing transaction.
    run_migrations(connection)
else:
    asyncio.run(run_online())
