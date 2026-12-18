import secrets

import pytest
from cryptography.fernet import Fernet

from scripts.prepare_gmail_secrets import prepare


def test_generates_valid_distinct_keys_without_printing_or_replacing(tmp_path, capsys):
    path = tmp_path / ".env"
    unrelated = secrets.token_urlsafe(32)
    path.write_text(
        f"GOOGLE_CLIENT_SECRET={unrelated}\nEMAIL_TOKEN_ENCRYPTION_KEY=\n", encoding="utf-8"
    )
    assert prepare(path)
    values = dict(line.split("=", 1) for line in path.read_text().splitlines())
    assert values["GOOGLE_CLIENT_SECRET"] == unrelated
    Fernet(values["EMAIL_TOKEN_ENCRYPTION_KEY"])
    assert len(values["OAUTH_STATE_SECRET"]) >= 32
    assert values["EMAIL_TOKEN_ENCRYPTION_KEY"] != values["OAUTH_STATE_SECRET"]
    original = path.read_bytes()
    assert not prepare(path)
    assert path.read_bytes() == original
    assert not capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [path]


def test_duplicate_assignments_leave_file_untouched(tmp_path):
    path = tmp_path / ".env"
    original = "EMAIL_TOKEN_ENCRYPTION_KEY=\nOAUTH_STATE_SECRET=\nOAUTH_STATE_SECRET=\n"
    path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        prepare(path)
    assert path.read_text() == original
