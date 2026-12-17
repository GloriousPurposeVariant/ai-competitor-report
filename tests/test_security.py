import secrets
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.security import customer_id_from_key, generate_api_key, hash_api_key, verify_api_key


def test_keys_are_random_and_bound_to_the_customer_and_pepper() -> None:
    owner = uuid4()
    first, second = generate_api_key(owner), generate_api_key(owner)
    pepper = SecretStr(secrets.token_urlsafe(32))
    digest = hash_api_key(first, pepper)
    assert first != second
    assert customer_id_from_key(first) == owner
    assert len(digest) == 64
    assert first not in digest
    assert verify_api_key(first, digest, pepper)
    assert not verify_api_key(second, digest, pepper)
    assert not verify_api_key(first, digest, SecretStr(secrets.token_urlsafe(32)))
    assert not verify_api_key(first.replace(owner.hex, uuid4().hex), digest, pepper)


@pytest.mark.parametrize("malformed", ["", "Bearer", "car_", "x" * 1000, "car_invalid.invalid"])
def test_malformed_keys_are_not_customer_identifiers(malformed: str) -> None:
    assert customer_id_from_key(malformed) is None
