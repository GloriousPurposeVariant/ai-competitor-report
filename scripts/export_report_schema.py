"""Export the backend report contract for the n8n prompt and provider adapters."""

import argparse
import json
from pathlib import Path

from app.report_schemas import Report

TARGET = Path("n8n/report.schema.json")


def schema_text() -> str:
    return json.dumps(Report.model_json_schema(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = schema_text()
    if args.check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != expected:
            print("Report schema export is stale; run python -m scripts.export_report_schema")
            return 1
    else:
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        TARGET.write_text(expected, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
