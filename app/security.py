import hashlib
import hmac
import re
import secrets
from uuid import UUID

from pydantic import SecretStr

KEY_FORMAT = re.compile(r"car_([0-9a-f]{32})\.[A-Za-z0-9_-]{43}")


def generate_api_key(customer_id: UUID) -> str:
    """The UUID locates a row; the random 256-bit suffix proves possession."""
    return f"car_{customer_id.hex}.{secrets.token_urlsafe(32)}"


def customer_id_from_key(api_key: str) -> UUID | None:
    match = KEY_FORMAT.fullmatch(api_key)
    return UUID(hex=match[1]) if match else None


def hash_api_key(api_key: str, pepper: SecretStr) -> str:
    return hmac.new(
        pepper.get_secret_value().encode(), api_key.encode(), hashlib.sha256
    ).hexdigest()


def verify_api_key(api_key: str, stored_hash: str, pepper: SecretStr) -> bool:
    return hmac.compare_digest(hash_api_key(api_key, pepper), stored_hash)
