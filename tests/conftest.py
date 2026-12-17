import os

import pytest
from pydantic import SecretStr

from app.config import Settings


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
