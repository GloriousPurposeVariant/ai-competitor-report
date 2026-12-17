import asyncio
import secrets
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.models import Customer
from app.security import verify_api_key
from scripts.seed_customers import run_seed, seed_customers


async def test_seed_stores_only_hashes_and_never_reprints_or_rotates_keys(
    model_engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    pepper = SecretStr(secrets.token_urlsafe(32))
    first = await seed_customers(factory, pepper)
    second = await seed_customers(factory, pepper)
    assert [row.name for row in first] == ["Customer A", "Customer B"]
    assert all(row.api_key is None for row in second)
    async with factory() as session:
        stored = {row.id: row for row in (await session.scalars(select(Customer))).all()}
    assert len(stored) == 2
    for row in first:
        assert row.api_key is not None
        raw_key = row.api_key.get_secret_value()
        assert verify_api_key(raw_key, stored[row.id].api_key_hash, pepper)
        assert raw_key not in repr(row)
        assert len(stored[row.id].api_key_hash) == 64


async def test_concurrent_seed_creates_each_customer_once(model_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    pepper = SecretStr(secrets.token_urlsafe(32))
    results = await asyncio.gather(seed_customers(factory, pepper), seed_customers(factory, pepper))
    assert sum(row.api_key is not None for result in results for row in result) == 2


async def test_seed_requires_pepper_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("API_KEY_PEPPER", raising=False)
    with pytest.raises(ValueError, match="API_KEY_PEPPER is required"):
        await run_seed()
