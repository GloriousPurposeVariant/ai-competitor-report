import base64
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr, StrictInt

STATE_TTL_SECONDS = 600


class InvalidOAuthState(ValueError):
    def __init__(self) -> None:
        super().__init__("OAuth state is invalid, expired, or already used")


class StateClaims(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    customer_id: UUID
    attempt_id: UUID
    issued_at: StrictInt
    expires_at: StrictInt


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def _signature(payload: str, secret: SecretStr) -> bytes:
    return hmac.digest(
        secret.get_secret_value().encode(), b"gmail-state-v1." + payload.encode("ascii"), "sha256"
    )


def create_state(
    customer_id: UUID, attempt_id: UUID, secret: SecretStr, *, now: int | None = None
) -> str:
    issued_at = int(time.time()) if now is None else now
    claims = StateClaims(
        customer_id=customer_id,
        attempt_id=attempt_id,
        issued_at=issued_at,
        expires_at=issued_at + STATE_TTL_SECONDS,
    )
    payload = _encode(json.dumps(claims.model_dump(mode="json"), separators=(",", ":")).encode())
    return payload + "." + _encode(_signature(payload, secret))


def read_state(value: str, secret: SecretStr, *, now: int | None = None) -> StateClaims:
    try:
        if len(value) > 2048:
            raise InvalidOAuthState()
        payload, signature = value.split(".")
        if not hmac.compare_digest(_signature(payload, secret), _decode(signature)):
            raise InvalidOAuthState()
        claims = StateClaims.model_validate_json(_decode(payload))
        current = int(time.time()) if now is None else now
        if (
            claims.expires_at <= current
            or claims.issued_at > current + 30
            or claims.expires_at - claims.issued_at != STATE_TTL_SECONDS
        ):
            raise InvalidOAuthState()
        return claims
    except (ValueError, TypeError):
        raise InvalidOAuthState() from None


def create_pkce() -> tuple[SecretStr, str]:
    verifier = secrets.token_urlsafe(64)
    return SecretStr(verifier), _encode(hashlib.sha256(verifier.encode("ascii")).digest())
