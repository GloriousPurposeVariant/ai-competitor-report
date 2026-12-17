import asyncio
from typing import Any, Literal
from uuid import UUID

import httpx

from app.config import Settings


class N8nError(Exception):
    def __init__(
        self,
        code: Literal["n8n_unreachable", "n8n_rejected", "n8n_not_configured"],
    ) -> None:
        self.code = code
        super().__init__(code)


async def trigger_analysis(settings: Settings, analysis_id: UUID, research: dict[str, Any]) -> None:
    if settings.n8n_webhook_token is None or settings.n8n_callback_secret is None:
        raise N8nError("n8n_not_configured")
    payload = {key: research[key] for key in ("company", "competitors", "priorities")}
    payload.update(
        analysis_id=str(analysis_id),
        callback_url=f"{str(settings.internal_api_base_url).rstrip('/')}/internal/n8n/callback/{analysis_id}",
    )
    async with httpx.AsyncClient(
        timeout=settings.n8n_request_timeout_seconds,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for attempt in range(settings.n8n_max_attempts):
            try:
                async with asyncio.timeout(settings.n8n_request_timeout_seconds):
                    response = await client.post(
                        str(settings.n8n_webhook_url),
                        json=payload,
                        headers={"X-Webhook-Token": settings.n8n_webhook_token.get_secret_value()},
                    )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                error = N8nError("n8n_unreachable")
            except (httpx.HTTPError, TimeoutError):
                # A read/write failure may happen AFTER acceptance; do not duplicate work.
                raise N8nError("n8n_unreachable") from None
            else:
                if response.is_success:
                    return  # Acknowledgement only; the callback carries the result.
                if response.status_code != 429:
                    raise N8nError("n8n_rejected")
                error = N8nError("n8n_rejected")
            if attempt + 1 == settings.n8n_max_attempts:
                raise error
            await asyncio.sleep(settings.n8n_retry_delay_seconds * (attempt + 1))
