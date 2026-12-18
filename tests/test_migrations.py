from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db import Base


async def test_upgrade_downgrade_and_model_parity(schema_engine: AsyncEngine) -> None:
    def check(connection: Connection) -> None:
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert set(inspect(connection).get_table_names()) == {
            "alembic_version",
            "customers",
            "email_connections",
            "analyses",
            "email_deliveries",
            "gmail_oauth_states",
        }
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        assert any(
            index["name"] == "uq_email_deliveries_inflight_analysis" and index["unique"]
            for index in inspect(connection).get_indexes("email_deliveries")
        )
        command.downgrade(config, "0001")
        assert "gmail_oauth_states" not in inspect(connection).get_table_names()
        assert "google_subject" not in {
            column["name"] for column in inspect(connection).get_columns("email_connections")
        }
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        assert inspect(connection).get_table_names() == ["alembic_version"]
        command.upgrade(config, "head")
        command.check(config)

    async with schema_engine.begin() as connection:
        await connection.run_sync(check)
