import json
from pathlib import Path

from scripts.export_report_schema import schema_text


def test_workflow_schema_matches_backend_contract():
    exported = Path("n8n/report.schema.json").read_text(encoding="utf-8")
    assert exported == schema_text()
    schema = json.loads(exported)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["profiles"]["minItems"] == 3
    assert schema["properties"]["comparison_table"]["minItems"] == 8
