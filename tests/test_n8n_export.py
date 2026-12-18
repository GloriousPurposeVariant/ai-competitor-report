import json
import secrets
from pathlib import Path

import pytest

from scripts.check_n8n_export import check_file, inspect, main


@pytest.mark.parametrize(
    "value",
    [
        {"credentials": {"httpHeaderAuth": {"id": "reference", "name": "Webhook"}}},
        {"parameters": {"apiKey": "={{ $env.LLM_API_KEY }}"}},
        {"name": "Authorization", "value": "={{ 'Bearer ' + $env.LLM_API_KEY }}"},
        {"jsCode": "const signingKey = $env.N8N_CALLBACK_SECRET;"},
        {"pinData": {}, "staticData": None},
    ],
)
def test_allows_references_without_secret_values(value: object) -> None:
    assert inspect(value) == []


@pytest.mark.parametrize(
    "kind",
    ["field", "header", "credential", "code", "url", "query", "pinned", "env_decoy"],
)
def test_rejects_credentials_without_echoing_them(kind: str) -> None:
    value = secrets.token_urlsafe(24)
    examples = {
        "field": {"refresh_token": value},
        "header": {"name": "Authorization", "value": "Bearer " + value},
        "credential": {"credentials": {"gmail": {"id": "ref", "data": {"token": value}}}},
        "code": {"jsCode": "const apiKey = '" + value + "';"},
        "url": {"url": "https://user:" + value + "@example.com"},
        "query": {"url": "https://example.com/?token=" + value},
        "pinned": {"pinData": {"Webhook": [{"json": {"token": value}}]}},
        "env_decoy": {"token": value + " {{ $env.UNRELATED }}"},
    }
    issues = inspect(examples[kind])
    assert issues
    assert value not in "\n".join(issues)


def test_reads_exports_and_fails_closed_on_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "workflow.json"
    path.write_text(json.dumps({"nodes": [], "connections": {}}), encoding="utf-8")
    assert check_file(path) == []
    path.write_text("{broken", encoding="utf-8")
    assert check_file(path) == ["unreadable or invalid JSON"]
    path.write_text("42", encoding="utf-8")
    assert check_file(path) == ["expected a workflow object or array"]
    assert check_file(tmp_path / "missing.json") == ["unreadable or invalid JSON"]


def test_required_export_does_not_accept_the_report_schema_alone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["check_n8n_export.py", "--require-export"])
    Path("n8n").mkdir()
    Path("n8n/report.schema.json").write_text("{}", encoding="utf-8")
    assert main() == 1
    Path("n8n/example.workflow.json").write_text('{"nodes": []}', encoding="utf-8")
    assert main() == 0
