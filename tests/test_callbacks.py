import asyncio
import json
from uuid import uuid4

import pytest

from app.callback_schemas import sign_callback
from app.main import app
from app.models import Analysis
from tests.report_factory import sample_report


@pytest.fixture
async def running_callback(authenticated_api):
    client, keys = authenticated_api
    async with app.state.session_factory.begin() as session:
        record = Analysis(
            customer_id=keys[0][0],
            input={
                "company": {"name": "A", "website": "https://a.example.com"},
                "competitors": [
                    {"name": name, "website": f"https://{name.lower()}.example.com"}
                    for name in ("B", "C")
                ],
            },
            recipient_email="r@example.com",
            status="running",
        )
        session.add(record)
    payload = {
        "analysis_id": str(record.id),
        "status": "completed",
        "report_json": sample_report(),
        "sources": [
            {
                "url": "https://example.com/",
                "title": "Example",
                "fetched_at": "2026-12-17T12:00:00Z",
            }
        ],
        "n8n_execution_id": "42",
    }
    payload["report_json"]["executive_summary"] = "Result <script>alert(1)</script>"
    return client, keys, record.id, payload


async def post_callback(client, analysis_id, payload=None, *, raw=None, signature=None):
    raw = raw if raw is not None else json.dumps(payload).encode()
    signature = signature or sign_callback(raw, app.state.settings.n8n_callback_secret)
    return await client.post(
        f"/internal/n8n/callback/{analysis_id}",
        content=raw,
        headers={"X-N8N-Signature": signature, "Content-Type": "application/json"},
    )


async def test_callback_completes_report_with_safe_html_and_separate_delivery(running_callback):
    client, keys, analysis_id, payload = running_callback
    response = await post_callback(client, analysis_id, payload)
    assert response.json() == {"status": "accepted"}
    async with app.state.session_factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert record.status == "completed" and record.finished_at
        assert record.report_json == payload["report_json"]
        assert record.sources == [dict(payload["sources"][0], snippet=None)]
        assert record.n8n_execution_id == "42"
    headers = {"Authorization": f"Bearer {keys[0][1]}"}
    result = await client.get(f"/analyses/{analysis_id}/report?format=html", headers=headers)
    assert "<script>" not in result.text and "&lt;script&gt;" in result.text
    detail = await client.get(f"/analyses/{analysis_id}", headers=headers)
    assert detail.json()["delivery_status"] == "not_requested"


@pytest.mark.parametrize("change", ["malformed", "wrong_company"])
async def test_bad_report_fails_cleanly_before_saving_any_format(running_callback, change):
    client, _, analysis_id, payload = running_callback
    if change == "malformed":
        payload["report_json"] = {"private": "raw upstream text"}
    else:
        payload["report_json"]["profiles"][0]["name"] = "Another customer"
    response = await post_callback(client, analysis_id, payload)
    assert response.status_code == 422 and "raw upstream text" not in response.text
    async with app.state.session_factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert record.status == "failed" and record.error_code == "invalid_report"
        assert record.report_json is record.report_markdown is record.report_html is None


async def test_callback_ignores_supplied_markdown_and_flags_unsupported_facts(running_callback):
    client, _, analysis_id, payload = running_callback
    payload["report_markdown"] = "Forged content absent from the report"
    payload["report_json"]["profiles"][0]["facts"] = [
        {"claim": "Invented market leadership", "source_url": "https://invented.example.com"}
    ]
    assert (await post_callback(client, analysis_id, payload)).status_code == 200
    async with app.state.session_factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert "Forged content" not in record.report_markdown
        assert "Invented market leadership" not in record.report_markdown
        assert record.report_json["profiles"][0]["facts"] == []
        assert "Some claims" in record.report_markdown


async def test_duplicate_and_concurrent_callbacks_preserve_first_result(running_callback, caplog):
    client, _, analysis_id, payload = running_callback
    responses = await asyncio.gather(
        *[post_callback(client, analysis_id, payload) for _ in range(2)]
    )
    assert sorted(response.json()["status"] for response in responses) == ["accepted", "ignored"]
    failed = {"analysis_id": str(analysis_id), "status": "failed", "error_code": "llm_error"}
    with caplog.at_level("INFO", logger="app.callbacks"):
        assert (await post_callback(client, analysis_id, failed)).json() == {"status": "ignored"}
    assert "analysis_callback_ignored" in caplog.text
    async with app.state.session_factory() as session:
        assert (await session.get(Analysis, analysis_id)).status == "completed"


async def test_bad_signature_and_cross_analysis_replay_do_not_mutate(running_callback):
    client, keys, analysis_id, payload = running_callback
    assert (await post_callback(client, analysis_id, payload, signature="bad")).status_code == 401
    raw = json.dumps(payload).encode()
    signature = sign_callback(raw, app.state.settings.n8n_callback_secret)
    assert (
        await post_callback(client, analysis_id, raw=raw + b" ", signature=signature)
    ).status_code == 401
    async with app.state.session_factory.begin() as session:
        other = Analysis(
            customer_id=keys[1][0], input={}, recipient_email="r@example.com", status="running"
        )
        session.add(other)
    assert (await post_callback(client, other.id, payload)).status_code == 409
    async with app.state.session_factory() as session:
        for target in (analysis_id, other.id):
            assert (await session.get(Analysis, target)).status == "running"


@pytest.mark.parametrize("code", ["llm_error", "research_failed", "n8n_failed", "invalid_report"])
async def test_failed_callback_records_known_error(running_callback, code):
    client, _, analysis_id, _ = running_callback
    response = await post_callback(
        client,
        analysis_id,
        {"analysis_id": str(analysis_id), "status": "failed", "error_code": code},
    )
    assert response.status_code == 200
    async with app.state.session_factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert record.status == "failed" and record.error_code == code
        assert record.report_json is None and record.finished_at


async def test_invalid_result_fails_running_analysis_without_echoing_input(running_callback):
    client, _, analysis_id, payload = running_callback
    payload["report_markdown"] = ""
    payload["private"] = "private upstream text"
    response = await post_callback(client, analysis_id, payload)
    assert response.status_code == 422 and "private upstream text" not in response.text
    async with app.state.session_factory() as session:
        assert (await session.get(Analysis, analysis_id)).error_code == "invalid_callback"


@pytest.mark.parametrize("raw", [b"not json", b"{}", b"null", b'{"x":NaN}', b'"\xff"'])
async def test_unbound_or_invalid_json_cannot_change_status(running_callback, raw):
    client, _, analysis_id, _ = running_callback
    assert (await post_callback(client, analysis_id, raw=raw)).status_code == 400
    async with app.state.session_factory() as session:
        assert (await session.get(Analysis, analysis_id)).status == "running"


async def test_callback_rejects_queued_unknown_and_oversize(running_callback):
    client, _, analysis_id, payload = running_callback
    async with app.state.session_factory.begin() as session:
        (await session.get(Analysis, analysis_id)).status = "queued"
    assert (await post_callback(client, analysis_id, payload)).status_code == 409
    missing = uuid4()
    payload["analysis_id"] = str(missing)
    assert (await post_callback(client, missing, payload)).status_code == 404
    assert (
        await post_callback(client, analysis_id, raw=b"x" * (2 * 1024 * 1024 + 1))
    ).status_code == 413
    app.state.settings.n8n_callback_secret = None
    assert (
        await client.post(f"/internal/n8n/callback/{analysis_id}", content=b"{}")
    ).status_code == 503
