import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.main import app
from app.models import Analysis, EmailConnection, EmailDelivery


@pytest.fixture
def analysis_body():
    return {
        "company": {"name": "A", "description": "Research tools"},
        "competitors": [
            {"name": "B", "website": "https://b.example.com"},
            {"name": "C", "website": "https://c.example.com"},
        ],
        "priorities": ["pricing"],
        "recipient_email": "reader@example.com",
    }


@respx.mock
async def test_create_and_read_are_owner_scoped(authenticated_api, analysis_body):
    client, keys = authenticated_api
    owner, key = keys[0]
    route = respx.post(str(app.state.settings.n8n_webhook_url)).respond(202)
    body = dict(analysis_body, customer_id=str(keys[1][0]), callback_url="https://evil.example.com")
    created = await client.post("/analyses", json=body, headers={"Authorization": f"Bearer {key}"})
    assert created.status_code == 202
    assert created.json()["status"] == "queued"
    path = "/analyses/" + created.json()["analysis_id"]
    detail = await client.get(path, headers={"Authorization": f"Bearer {key}"})
    assert detail.json()["status"] == "running"
    assert detail.json()["started_at"]
    assert detail.json()["delivery_status"] == "not_requested"
    assert detail.json()["report_json"] is None
    payload = json.loads(route.calls[0].request.content)
    assert "recipient_email" not in payload and "customer_id" not in payload
    assert payload["callback_url"].startswith("http://api:8000/internal/n8n/callback/")
    async with app.state.session_factory() as session:
        record = await session.get(Analysis, UUID(created.json()["analysis_id"]))
        assert record.customer_id == owner
        assert record.recipient_email == analysis_body["recipient_email"]
        assert "recipient_email" not in record.input
    for suffix in ("", "/report?format=json", "/report?format=markdown", "/report?format=html"):
        forbidden = await client.get(
            path + suffix, headers={"Authorization": f"Bearer {keys[1][1]}"}
        )
        assert forbidden.status_code == 404
    assert (
        await client.get(path + "/report", headers={"Authorization": f"Bearer {key}"})
    ).status_code == 409
    assert (
        await client.get(f"/analyses/{uuid4()}", headers={"Authorization": f"Bearer {key}"})
    ).status_code == 404


@respx.mock
async def test_invalid_or_unauthenticated_create_does_not_dispatch(
    authenticated_api, analysis_body
):
    client, keys = authenticated_api
    assert (await client.post("/analyses", json=analysis_body)).status_code == 401
    analysis_body["recipient_email"] = "private-invalid-input"
    response = await client.post(
        "/analyses", json=analysis_body, headers={"Authorization": f"Bearer {keys[0][1]}"}
    )
    assert response.status_code == 422
    assert "private-invalid-input" not in response.text
    async with app.state.session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Analysis)) == 0
    assert not respx.calls


@respx.mock
async def test_unreachable_n8n_exposes_safe_failure(authenticated_api, analysis_body):
    client, keys = authenticated_api
    headers = {"Authorization": f"Bearer {keys[0][1]}"}
    respx.post(str(app.state.settings.n8n_webhook_url)).mock(
        side_effect=httpx.ConnectError("private")
    )
    created = await client.post("/analyses", json=analysis_body, headers=headers)
    response = await client.get("/analyses/" + created.json()["analysis_id"], headers=headers)
    assert response.json()["status"] == "failed"
    assert response.json()["error_code"] == "n8n_unreachable"
    assert response.json()["finished_at"]
    assert "private" not in response.text


@pytest.mark.parametrize(
    "format,media",
    [("json", "application/json"), ("markdown", "text/markdown"), ("html", "text/html")],
)
async def test_report_formats(authenticated_api, format, media):
    client, keys = authenticated_api
    async with app.state.session_factory.begin() as session:
        record = Analysis(
            customer_id=keys[0][0],
            input={},
            recipient_email="r@example.com",
            status="completed",
            report_json={"summary": "done"},
            report_markdown="# done",
            report_html="<pre># done</pre>",
        )
        session.add(record)
    path = f"/analyses/{record.id}"
    headers = {"Authorization": f"Bearer {keys[0][1]}"}
    detail = (await client.get(path, headers=headers)).json()
    assert detail["report_json"] == {"summary": "done"}
    assert detail["report_markdown"] == "# done"
    response = await client.get(path + "/report", params={"format": format}, headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert response.headers["cache-control"] == "no-store"
    if format == "html":
        assert "sandbox" in response.headers["content-security-policy"]
    async with app.state.session_factory.begin() as session:
        missing = await session.get(Analysis, record.id)
        missing.report_json = missing.report_markdown = missing.report_html = None
    assert (
        await client.get(path + "/report", params={"format": format}, headers=headers)
    ).status_code == 409


async def test_latest_delivery_failure_does_not_change_completed_analysis(authenticated_api):
    client, keys = authenticated_api
    async with app.state.session_factory.begin() as session:
        record = Analysis(
            customer_id=keys[0][0],
            input={},
            recipient_email="r@example.com",
            status="completed",
            report_json={"summary": "done"},
        )
        connection = EmailConnection(
            customer_id=keys[0][0],
            sender_email="sender@example.com",
            encrypted_refresh_token="unused-test-placeholder",
        )
        session.add_all([record, connection])
        await session.flush()
        now = datetime.now(UTC)
        for status, created in [("queued", now - timedelta(seconds=1)), ("failed", now)]:
            session.add(
                EmailDelivery(
                    analysis_id=record.id,
                    customer_id=keys[0][0],
                    connection_id=connection.id,
                    sender_email=connection.sender_email,
                    recipient_email=record.recipient_email,
                    status=status,
                    created_at=created,
                )
            )
    response = await client.get(
        f"/analyses/{record.id}", headers={"Authorization": f"Bearer {keys[0][1]}"}
    )
    assert response.json()["status"] == "completed"
    assert response.json()["delivery_status"] == "failed"
    assert response.json()["report_json"] == {"summary": "done"}
