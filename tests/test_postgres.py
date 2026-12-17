import os

import asyncpg
import pytest


@pytest.mark.skipif(not os.getenv("TEST_DB_HOST"), reason="run with Compose or CI PostgreSQL")
async def test_postgres_supports_transactions_and_jsonb() -> None:
    connection = await asyncpg.connect(
        host=os.environ["TEST_DB_HOST"],
        port=int(os.getenv("TEST_DB_PORT", "5432")),
        user=os.getenv("TEST_DB_USER", "competitor"),
        password=os.getenv("TEST_DB_PASSWORD"),
        database=os.getenv("TEST_DB_NAME", "competitor"),
        timeout=5,
    )
    try:
        async with connection.transaction():
            await connection.execute("CREATE TEMP TABLE smoke (report JSONB) ON COMMIT DROP")
            await connection.execute("INSERT INTO smoke VALUES ($1::jsonb)", '{"status":"ok"}')
            assert await connection.fetchval("SELECT report->>'status' FROM smoke") == "ok"
        assert await connection.fetchval("SELECT to_regclass('pg_temp.smoke')") is None
    finally:
        await connection.close()
