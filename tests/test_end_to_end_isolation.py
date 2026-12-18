"""Real API/database flow with offline research callbacks and mocked email HTTP."""

import io
import json
import logging
import secrets
from uuid import UUID, uuid4

import httpx
import pytest
import respx

from app.brevo_client import SEND_URL, SENDERS_URL
from app.logging_config import JsonFormatter
from app.main import app
from tests.report_factory import sample_report
from tests.test_brevo_connections import configure_brevo_only, connect, sender_payload
from tests.test_callbacks import post_callback
from tests.test_connections import auth


def research_input(index):
    names = ("A", "B", "C") if index == 1 else ("D", "E", "F")
    profiles = [{"name": name, "website": f"https://{name.lower()}.example.com/"} for name in names]
    return {
        "company": profiles[0],
        "competitors": profiles[1:],
        "recipient_email": f"recipient{index}@example.com",
    }


@pytest.fixture
def workflow_events():
    logger = logging.getLogger("app")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    try:
        yield output
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)


@respx.mock
async def test_two_customers_complete_reports_and_deliver_without_cross_access(
    authenticated_api, workflow_events
):
    client, customers = authenticated_api
    configure_brevo_only()
    provider_keys = [secrets.token_urlsafe(48), secrets.token_urlsafe(48)]
    webhook = respx.post(str(app.state.settings.n8n_webhook_url)).respond(202)

    def sender_check(request):
        index = provider_keys.index(request.headers["api-key"]) + 1
        return httpx.Response(200, json=sender_payload(index))

    def send_message(request):
        index = provider_keys.index(request.headers["api-key"]) + 1
        message = json.loads(request.content)
        assert message["sender"] == {"id": index}
        assert message["to"] == [{"email": f"recipient{index}@example.com"}]
        assert f"Private report {index}" in message["textContent"]
        return httpx.Response(201, json={"messageId": f"<message{index}@example.com>"})

    respx.get(SENDERS_URL).mock(side_effect=sender_check)
    sending = respx.post(SEND_URL).mock(side_effect=send_message)
    analyses, connections = [], []
    for index, ((owner, key), provider_key) in enumerate(
        zip(customers, provider_keys, strict=True), 1
    ):
        other_owner = customers[2 - index][0]
        identity = await client.get(
            "/me", headers=auth(key), params={"customer_id": str(other_owner)}
        )
        assert identity.json()["id"] == str(owner)
        connected = await connect(client, key, provider_key, index)
        assert connected.status_code == 201
        connections.append(connected.json()["id"])
        body = research_input(index)
        created = await client.post("/analyses", headers=auth(key), json=body)
        assert created.status_code == 202
        analysis_id = created.json()["analysis_id"]
        analyses.append(analysis_id)
        report = sample_report()
        report["executive_summary"] = f"Private report {index}"
        for profile, company in zip(
            report["profiles"], [body["company"], *body["competitors"]], strict=True
        ):
            profile.update(company)
        callback = {
            "analysis_id": analysis_id,
            "status": "completed",
            "report_json": report,
            "sources": [
                {
                    "url": body["company"]["website"],
                    "title": "Public fixture",
                    "fetched_at": "2026-12-18T10:00:00Z",
                }
            ],
        }
        # A customer key cannot authorize an internal callback.
        rejected = await client.post(
            f"/internal/n8n/callback/{analysis_id}", headers=auth(key), json=callback
        )
        assert rejected.status_code == 401
        assert (await post_callback(client, analysis_id, callback)).status_code == 200
        events = [json.loads(line) for line in workflow_events.getvalue().splitlines()]
        assert any(
            event["event"] == "analysis_created"
            and event.get("analysis_id") == analysis_id
            and event.get("request_id") == created.headers["x-request-id"]
            for event in events
        )

    assert webhook.call_count == 2
    for index, ((_, key), analysis_id, connection_id) in enumerate(
        zip(customers, analyses, connections, strict=True), 1
    ):
        other_analysis, other_connection = analyses[2 - index], connections[2 - index]
        listing = (await client.get("/connections", headers=auth(key))).json()
        assert [item["id"] for item in listing] == [connection_id]
        for method, suffix in [
            ("GET", ""),
            ("GET", "/report?format=json"),
            ("GET", "/report?format=markdown"),
            ("GET", "/report?format=html"),
            ("GET", "/deliveries"),
            ("POST", "/deliveries"),
        ]:
            foreign = await client.request(
                method, f"/analyses/{other_analysis}{suffix}", headers=auth(key)
            )
            missing = await client.request(
                method, f"/analyses/{uuid4()}{suffix}", headers=auth(key)
            )
            assert foreign.status_code == missing.status_code == 404
            assert foreign.json() == missing.json()
        assert (
            await client.delete("/connections/" + other_connection, headers=auth(key))
        ).status_code == 404
        for format_name in ("json", "markdown", "html"):
            own_report = await client.get(
                f"/analyses/{analysis_id}/report?format={format_name}", headers=auth(key)
            )
            assert own_report.status_code == 200 and f"Private report {index}" in own_report.text
        path = f"/analyses/{analysis_id}/deliveries"
        override = await client.post(
            path,
            headers=auth(key),
            json={"recipient_email": "override@example.com", "connection_id": other_connection},
        )
        assert override.status_code == 422
        assert (await client.post(path, headers=auth(key))).status_code == 202
        delivery = (await client.get(path, headers=auth(key))).json()[0]
        assert delivery["status"] == "sent" and delivery["connection_id"] == connection_id
        assert delivery["provider_message_id"] == f"<message{index}@example.com>"
        assert (await client.post(path, headers=auth(key))).json()[
            "error_code"
        ] == "delivery_already_sent"
        assert (await client.get(f"/analyses/{analysis_id}", headers=auth(key))).json()[
            "status"
        ] == "completed"
        assert (
            await client.delete("/connections/" + connection_id, headers=auth(key))
        ).status_code == 204

    assert sending.call_count == 2
    output = workflow_events.getvalue()
    for private in [
        *provider_keys,
        *(key for _, key in customers),
        "Private report 1",
        "Private report 2",
        "recipient1@example.com",
    ]:
        assert private not in output
        assert private not in b"".join(call.request.content for call in webhook.calls).decode()
    for line in output.splitlines():
        event = json.loads(line)
        assert UUID(event["request_id"])


@pytest.mark.parametrize("credential", ["missing", "malformed"])
@respx.mock
async def test_every_customer_endpoint_requires_authentication(authenticated_api, credential):
    client, _ = authenticated_api
    identifier = str(uuid4())
    headers = {} if credential == "missing" else {"Authorization": "Bearer invalid"}
    endpoints = [
        ("GET", "/me", None),
        ("POST", "/analyses", research_input(1)),
        ("GET", f"/analyses/{identifier}", None),
        ("GET", f"/analyses/{identifier}/report", None),
        ("GET", f"/analyses/{identifier}/deliveries", None),
        ("POST", f"/analyses/{identifier}/deliveries", None),
        ("GET", "/connections", None),
        ("GET", "/connections/gmail/start", None),
        (
            "POST",
            "/connections/brevo",
            {"api_key": secrets.token_urlsafe(32), "sender_email": "sender@example.com"},
        ),
        ("DELETE", f"/connections/{identifier}", None),
    ]
    for method, path, body in endpoints:
        response = await client.request(method, path, headers=headers, json=body)
        assert response.status_code == 401
        assert response.json()["error_code"] == "invalid_api_key"
        assert response.headers["www-authenticate"] == "Bearer"
    assert not respx.calls
