import secrets
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.token_protection import TokenProtectionError, open_token, seal_token


@pytest.mark.parametrize("credential_purpose", ["gmail_refresh", "brevo_api_key"])
def test_tokens_are_encrypted_and_bound_to_the_owner_and_purpose(credential_purpose):
    key, owner = SecretStr(Fernet.generate_key().decode()), uuid4()
    value = SecretStr(secrets.token_urlsafe(48))
    ciphertext = seal_token(value, key, owner, credential_purpose)
    assert value.get_secret_value() not in ciphertext
    assert open_token(ciphertext, key, owner, credential_purpose) == value
    assert ciphertext != seal_token(value, key, owner, credential_purpose)
    other_provider = "gmail_refresh" if credential_purpose == "brevo_api_key" else "brevo_api_key"
    for wrong_owner, purpose in [
        (uuid4(), credential_purpose),
        (owner, "gmail_pkce"),
        (owner, other_provider),
    ]:
        with pytest.raises(TokenProtectionError) as error:
            open_token(ciphertext, key, wrong_owner, purpose)
        assert value.get_secret_value() not in str(error.value)


@pytest.mark.parametrize("problem", ["key", "corrupt", "plaintext", "non_ascii", "bad_envelope"])
def test_invalid_or_swapped_ciphertext_fails_without_exposing_its_content(problem):
    key, owner = SecretStr(Fernet.generate_key().decode()), uuid4()
    value = SecretStr(secrets.token_urlsafe(48))
    ciphertext = seal_token(value, key, owner, "gmail_refresh")
    if problem == "key":
        key = SecretStr(Fernet.generate_key().decode())
    elif problem == "corrupt":
        ciphertext = ciphertext[:-8] + "invalid"
    elif problem == "plaintext":
        ciphertext = value.get_secret_value()
    elif problem == "non_ascii":
        ciphertext = "not encrypted: \u2603"
    else:
        ciphertext = Fernet(key.get_secret_value()).encrypt(b"[]").decode()
    with pytest.raises(TokenProtectionError) as error:
        open_token(ciphertext, key, owner, "gmail_refresh")
    assert value.get_secret_value() not in str(error.value)
