import base64
import hashlib
import secrets
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.oauth_state import InvalidOAuthState, create_pkce, create_state, read_state


def test_state_binds_customer_attempt_and_ten_minute_deadline():
    owner, attempt, key = uuid4(), uuid4(), SecretStr(secrets.token_urlsafe(32))
    value = create_state(owner, attempt, key, now=1000)
    claims = read_state(value, key, now=1599)
    assert claims.customer_id == owner and claims.attempt_id == attempt
    assert claims.expires_at == 1600
    with pytest.raises(InvalidOAuthState):
        read_state(value, key, now=1600)
    with pytest.raises(InvalidOAuthState):
        read_state(value, key, now=900)


@pytest.mark.parametrize("problem", ["key", "payload", "signature", "malformed", "huge", "unicode"])
def test_state_rejects_tampering_and_malformed_values(problem):
    key = SecretStr(secrets.token_urlsafe(32))
    value = create_state(uuid4(), uuid4(), key, now=1000)
    if problem == "key":
        key = SecretStr(secrets.token_urlsafe(32))
    elif problem == "payload":
        value = "A" + value[1:]
    elif problem == "signature":
        value = value.split(".")[0] + ".invalid"
    elif problem == "malformed":
        value = "not.a.signed.state"
    elif problem == "huge":
        value = "a" * 2049
    else:
        value = "\u2603.invalid"
    with pytest.raises(InvalidOAuthState):
        read_state(value, key, now=1000)


def test_pkce_uses_random_verifiers_and_sha256_challenges():
    verifier, challenge = create_pkce()
    assert 43 <= len(verifier.get_secret_value()) <= 128
    assert (
        challenge
        == base64.urlsafe_b64encode(hashlib.sha256(verifier.get_secret_value().encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert create_pkce()[0] != verifier
    assert verifier.get_secret_value() not in repr(verifier)
