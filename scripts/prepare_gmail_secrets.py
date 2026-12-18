"""Fill missing local Gmail protection keys without displaying or replacing secrets."""

import os
import re
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet

KEYS = ("EMAIL_TOKEN_ENCRYPTION_KEY", "OAUTH_STATE_SECRET")


def prepare(path: Path) -> bool:
    original = path.read_text(encoding="utf-8-sig")
    lines = original.splitlines()
    changed = False
    for key in KEYS:
        matches = [i for i, line in enumerate(lines) if re.match(rf"^\s*{key}\s*=", line)]
        if len(matches) > 1:
            raise ValueError("Remove duplicate Gmail protection-key assignments before continuing")
        if matches:
            value = lines[matches[0]].split("=", 1)[1].strip()
            if value and value not in {"''", '""'}:
                continue
        generated = (
            Fernet.generate_key().decode()
            if key == "EMAIL_TOKEN_ENCRYPTION_KEY"
            else secrets.token_urlsafe(32)
        )
        if matches:
            lines[matches[0]] = key + "=" + generated
        else:
            lines.append(key + "=" + generated)
        changed = True
    if not changed:
        return False
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".env.", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write("\n".join(lines) + "\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True


def main() -> None:
    try:
        changed = prepare(Path(".env"))
    except FileNotFoundError:
        raise SystemExit("Create the ignored .env from .env.example first") from None
    except (OSError, ValueError):
        raise SystemExit(
            "Could not update .env; check permissions and duplicate key assignments"
        ) from None
    print(
        "Missing Gmail protection keys saved privately to .env."
        if changed
        else "Existing Gmail protection keys preserved."
    )


if __name__ == "__main__":
    main()
