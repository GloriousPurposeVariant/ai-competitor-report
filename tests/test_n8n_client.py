import asyncio
import json
import secrets
from uuid import uuid4

import httpx
import pytest
import respx
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.n8n_client import N8nError, trigger_analysis


@pytest.fixture
def workflow_settings() -> Settings:
    return Settings(
        _env_file=None,
        n8n_webhook_token=SecretStr(secrets.token_urlsafe(32)),
        n8n_callback_secret=SecretStr(secrets.token_urlsafe(32)),
        n8n_retry_delay_seconds=0,
    )


RESEARCH = {"company": {"name": "A"}, "competitors": [], "priorities": []}


@respx.mock
async def test_trigger_payload_has_no_customer_secrets_or_recipient(workflow_settings) -> None:
    route = respx.post(str(workflow_settings.n8n_webhook_url)).respond(202)
    analysis_id = uuid4()
    await trigger_analysis(
        workflow_settings,
        analysis_id,
        {
            **RESEARCH,
            "recipient_email": "recipient@example.com",
            "customer_id": str(uuid4()),
            "refresh_token": secrets.token_urlsafe(32),
            "callback_url": "https://untrusted.example.com",
        },
    )
    request = route.calls.last.request
    payload = json.loads(request.content)
    assert set(payload) == {"company", "competitors", "priorities", "analysis_id", "callback_url"}
    assert payload["callback_url"] == f"http://api:8000/internal/n8n/callback/{analysis_id}"
    assert (
        request.headers["x-webhook-token"] == workflow_settings.n8n_webhook_token.get_secret_value()
    )


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
@respx.mock
async def test_connection_failures_retry_with_a_bound(workflow_settings, failure) -> None:
    route = respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=failure("not logged")
    )
    with pytest.raises(N8nError, match="n8n_unreachable"):
        await trigger_analysis(workflow_settings, uuid4(), RESEARCH)
    assert route.call_count == 3


@respx.mock
async def test_retry_can_recover_from_rate_limit(workflow_settings) -> None:
    route = respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(202),
        ]
    )
    await trigger_analysis(workflow_settings, uuid4(), RESEARCH)
    assert route.call_count == 2


@pytest.mark.parametrize("status", [302, 401, 404, 500, 503])
@respx.mock
async def test_rejections_and_redirects_do_not_retry(workflow_settings, status) -> None:
    route = respx.post(str(workflow_settings.n8n_webhook_url)).respond(
        status, text="private upstream error"
    )
    with pytest.raises(N8nError, match="^n8n_rejected$"):
        await trigger_analysis(workflow_settings, uuid4(), RESEARCH)
    assert route.call_count == 1


@respx.mock
async def test_read_timeout_is_ambiguous_and_does_not_retry(workflow_settings) -> None:
    route = respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=httpx.ReadTimeout("private")
    )
    with pytest.raises(N8nError, match="^n8n_unreachable$"):
        await trigger_analysis(workflow_settings, uuid4(), RESEARCH)
    assert route.call_count == 1


@respx.mock
async def test_overall_attempt_deadline(workflow_settings) -> None:
    async def slow_response(request):
        await asyncio.sleep(1)
        return httpx.Response(202)

    route = respx.post(str(workflow_settings.n8n_webhook_url)).mock(side_effect=slow_response)
    settings = workflow_settings.model_copy(update={"n8n_request_timeout_seconds": 0.01})
    with pytest.raises(N8nError, match="n8n_unreachable"):
        await trigger_analysis(settings, uuid4(), RESEARCH)
    assert route.call_count <= 1


async def test_missing_secrets_fail_closed(workflow_settings) -> None:
    for field in ["n8n_webhook_token", "n8n_callback_secret"]:
        with pytest.raises(N8nError, match="n8n_not_configured"):
            await trigger_analysis(
                workflow_settings.model_copy(update={field: None}), uuid4(), RESEARCH
            )


@pytest.mark.parametrize(
    "url", ["http://user@example.com", "http://api/?token=value", "http://api/#value"]
)
def test_service_urls_cannot_embed_credentials(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(n8n_webhook_url=url)
