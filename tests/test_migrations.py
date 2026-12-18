import secrets
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect, text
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
        columns = {
            column["name"] for column in inspect(connection).get_columns("email_connections")
        }
        assert {"provider_identity", "encrypted_credential"} <= columns
        assert "encrypted_refresh_token" not in columns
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


async def test_provider_migration_preserves_credentials_and_refuses_data_loss(schema_engine):
    def check(connection):
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "0002")
        owner, connection_id, ciphertext = uuid4(), uuid4(), secrets.token_urlsafe(48)
        connection.execute(
            text("INSERT INTO customers (id, name, api_key_hash) VALUES (:id, 'A', :hash)"),
            {"id": owner, "hash": secrets.token_hex(32)},
        )
        connection.execute(
            text(
                "INSERT INTO email_connections "
                "(id, customer_id, sender_email, encrypted_refresh_token, google_subject) "
                "VALUES (:id, :owner, 'a@example.com', :ciphertext, '123')"
            ),
            {"id": connection_id, "owner": owner, "ciphertext": ciphertext},
        )
        command.upgrade(config, "head")
        assert connection.execute(
            text("SELECT encrypted_credential, provider_identity FROM email_connections")
        ).one() == (ciphertext, "123")
        command.downgrade(config, "0002")
        assert (
            connection.scalar(text("SELECT encrypted_refresh_token FROM email_connections"))
            == ciphertext
        )
        command.upgrade(config, "head")
        connection.execute(
            text(
                "INSERT INTO email_connections "
                "(id, customer_id, provider, sender_email, encrypted_credential, status) "
                "VALUES (:id, :owner, 'brevo', 'b@example.com', :ciphertext, 'revoked')"
            ),
            {"id": uuid4(), "owner": owner, "ciphertext": ciphertext},
        )
        with pytest.raises(RuntimeError, match="non-Gmail"):
            command.downgrade(config, "0002")

    async with schema_engine.begin() as connection:
        await connection.run_sync(check)
