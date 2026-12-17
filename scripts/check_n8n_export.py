"""Reject credential material in workflow exports without printing its value."""

import argparse
import json
import re
from pathlib import Path

SENSITIVE_NAMES = {
    "apikey",
    "authorization",
    "password",
    "secret",
    "token",
    "accesstoken",
    "refreshtoken",
    "clientsecret",
    "encryptionkey",
    "xwebhooktoken",
    "xapikey",
    "cookie",
    "privatekey",
    "bearertoken",
}
ENV_REFERENCE = re.compile(
    r"^=?\{\{\s*(?:(?:'Bearer '|'Basic '|\"Bearer \"|\"Basic \")\s*\+\s*)?"
    r"\$env\.[A-Z][A-Z0-9_]*\s*\}\}$"
)
LITERAL_SECRET = re.compile(
    r"(?i)(?:bearer|basic)\s+[a-z0-9+/=_\-.]{8,}"
    r"|https?://[^/\s:@]+:[^/\s@]+@"
    r"|[?&](?:api[_-]?key|token|password|secret)=[^&\s{]+"
    r"|(?:api[_-]?key|password|secret|(?:refresh[_-]?|access[_-]?)?token)"
    r"\s*['\"]?\s*[:=]\s*['\"][^'\"]+['\"]"
    r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
)


def sensitive(name: str) -> bool:
    return re.sub(r"[^a-z]", "", name.lower()) in SENSITIVE_NAMES


def environment_reference(value: object) -> bool:
    return isinstance(value, str) and ENV_REFERENCE.fullmatch(value) is not None


def credential_references(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(ref, dict)
        and set(ref) <= {"id", "name"}
        and all(isinstance(item, str) for item in ref.values())
        for ref in value.values()
    )


def inspect(value: object, location: str = "$") -> list[str]:
    issues: list[str] = []
    if isinstance(value, dict):
        # HTTP Request nodes encode headers/query fields as name/value pairs.
        if isinstance(value.get("name"), str) and sensitive(value["name"]):
            candidate = value.get("value")
            if candidate and not environment_reference(candidate):
                issues.append(f"{location}: literal sensitive parameter")
        for key, child in value.items():
            path = f"{location}.{key}"
            if key in {"pinData", "staticData"} and child:
                issues.append(f"{path}: remove saved execution data")
            elif key == "credentials":
                if not credential_references(child):
                    issues.append(f"{path}: only credential names/IDs are allowed")
            elif sensitive(key) and child and not environment_reference(child):
                issues.append(f"{path}: literal sensitive field")
            issues.extend(inspect(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            issues.extend(inspect(child, f"{location}[{index}]"))
    elif (
        isinstance(value, str) and not environment_reference(value) and LITERAL_SECRET.search(value)
    ):
        issues.append(f"{location}: possible embedded secret")
    return issues


def check_file(path: Path) -> list[str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return ["unreadable or invalid JSON"]
    if not isinstance(value, (dict, list)):
        return ["expected a workflow object or array"]
    return inspect(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--require-export", action="store_true")
    args = parser.parse_args()
    paths = args.paths or sorted(Path("n8n").rglob("*.json"))
    if not paths:
        print("No n8n exports found (workflow implementation begins in M3).")
        return 1 if args.require_export else 0
    failed = False
    for path in paths:
        for issue in check_file(path):
            print(f"{path}: {issue}")
            failed = True
    if not failed:
        print(f"Checked {len(paths)} n8n export(s): no credential material detected.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
