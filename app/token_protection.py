import json
from typing import Literal
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

Purpose = Literal["gmail_refresh", "gmail_pkce", "brevo_api_key"]


class TokenProtectionError(ValueError):
    def __init__(self) -> None:
        super().__init__("Stored credential could not be decrypted for this customer")


def seal_token(value: SecretStr, key: SecretStr, owner: UUID, purpose: Purpose) -> str:
    payload = json.dumps(
        {"owner": str(owner), "purpose": purpose, "value": value.get_secret_value()},
        separators=(",", ":"),
    ).encode()
    return Fernet(key.get_secret_value()).encrypt(payload).decode("ascii")


def open_token(ciphertext: str, key: SecretStr, owner: UUID, purpose: Purpose) -> SecretStr:
    try:
        payload = json.loads(Fernet(key.get_secret_value()).decrypt(ciphertext.encode("ascii")))
        if (
            not isinstance(payload, dict)
            or payload.get("owner") != str(owner)
            or payload.get("purpose") != purpose
            or not isinstance(payload.get("value"), str)
            or not payload["value"]
        ):
            raise TokenProtectionError()
        return SecretStr(payload["value"])
    except (InvalidToken, ValueError, TypeError):
        raise TokenProtectionError() from None
