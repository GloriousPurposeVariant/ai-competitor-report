import secrets
from uuid import uuid4

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models import Customer, EmailConnection


async def test_customer_hashes_are_unique(model_engine: AsyncEngine) -> None:
    digest = secrets.token_hex(32)
    async with model_engine.begin() as connection:
        await connection.execute(insert(Customer).values(name="Customer A", api_key_hash=digest))
    with pytest.raises(IntegrityError):
        async with model_engine.begin() as connection:
            await connection.execute(
                insert(Customer).values(name="Customer B", api_key_hash=digest)
            )


@pytest.mark.parametrize("second_provider", ["gmail", "brevo"])
async def test_only_one_active_connection_per_customer(
    model_engine: AsyncEngine, second_provider: str
) -> None:
    owner = uuid4()
    async with model_engine.begin() as connection:
        await connection.execute(
            insert(Customer).values(id=owner, name="Customer A", api_key_hash=secrets.token_hex(32))
        )
        for status in ["active", "revoked", "error"]:
            await connection.execute(
                insert(EmailConnection).values(
                    customer_id=owner,
                    sender_email="sender@example.test",
                    status=status,
                    encrypted_refresh_token=secrets.token_urlsafe(32),
                )
            )
    with pytest.raises(IntegrityError):
        async with model_engine.begin() as connection:
            await connection.execute(
                insert(EmailConnection).values(
                    customer_id=owner,
                    provider=second_provider,
                    sender_email="second@example.test",
                    encrypted_refresh_token=secrets.token_urlsafe(32),
                )
            )


@pytest.mark.parametrize("status,owner_exists", [("invalid", True), ("active", False)])
async def test_connection_rejects_invalid_status_and_missing_owner(
    model_engine: AsyncEngine, status: str, owner_exists: bool
) -> None:
    owner = uuid4()
    if owner_exists:
        async with model_engine.begin() as connection:
            await connection.execute(
                insert(Customer).values(
                    id=owner,
                    name="Customer A",
                    api_key_hash=secrets.token_hex(32),
                )
            )
    with pytest.raises(IntegrityError):
        async with model_engine.begin() as connection:
            await connection.execute(
                insert(EmailConnection).values(
                    customer_id=owner,
                    status=status,
                    sender_email="sender@example.test",
                    encrypted_refresh_token=secrets.token_urlsafe(32),
                )
            )
