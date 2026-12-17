"""Create demo customers and display newly generated API keys exactly once."""

import asyncio
import json
import sys
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import create_engine
from app.models import Customer
from app.security import generate_api_key, hash_api_key

DEMO_CUSTOMERS = [
    (uuid5(NAMESPACE_URL, "ai-competitor-report/demo/a"), "Customer A"),
    (uuid5(NAMESPACE_URL, "ai-competitor-report/demo/b"), "Customer B"),
]


@dataclass(frozen=True)
class SeedResult:
    id: UUID
    name: str
    api_key: SecretStr | None = field(default=None, repr=False)


async def seed_customers(
    factory: async_sessionmaker[AsyncSession],
    pepper: SecretStr,
) -> list[SeedResult]:
    results: list[SeedResult] = []
    async with factory.begin() as session:
        # Serialize concurrent seed commands without resetting any existing key.
        await session.execute(text("SELECT pg_advisory_xact_lock(87012001)"))
        for customer_id, name in DEMO_CUSTOMERS:
            existing = await session.get(Customer, customer_id)
            if existing:
                results.append(SeedResult(existing.id, existing.name))
                continue
            key = generate_api_key(customer_id)
            session.add(Customer(id=customer_id, name=name, api_key_hash=hash_api_key(key, pepper)))
            results.append(SeedResult(customer_id, name, SecretStr(key)))
    return results  # Only return keys after both inserts have committed.


async def run_seed() -> list[SeedResult]:
    settings = Settings()
    if settings.api_key_pepper is None:
        raise ValueError("API_KEY_PEPPER is required")
    engine = create_engine(settings)
    try:
        return await seed_customers(
            async_sessionmaker(engine, expire_on_commit=False), settings.api_key_pepper
        )
    finally:
        await engine.dispose()


def main() -> int:
    try:
        results = asyncio.run(run_seed())
    except (ValueError, SQLAlchemyError, OSError):
        print("Seeding failed. Check DB settings, migrations and API_KEY_PEPPER.", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "customers": [
                    {
                        "id": str(row.id),
                        "name": row.name,
                        "created": row.api_key is not None,
                        **({"api_key": row.api_key.get_secret_value()} if row.api_key else {}),
                    }
                    for row in results
                ]
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
