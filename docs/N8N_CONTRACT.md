# API and n8n contract (M2/M3)

This contract is provider independent. The reusable research workflow validates
input before acknowledging it and signs both success and failure callbacks.
See [n8n setup and offline engine checks](n8n.md); no live provider or Google
credentials are needed for automated checks.

## Dispatch

The API commits `queued`, returns 202, then a background task atomically claims it
as `running` and commits before HTTP. Only one worker can claim a row. It POSTs to
`N8N_WEBHOOK_URL` with `X-Webhook-Token` from the environment and this allowlist:

```json
{
  "analysis_id": "00000000-0000-4000-8000-000000000001",
  "company": {"name": "Example", "website": null, "description": "Research tools"},
  "competitors": [
    {"name": "First", "website": "https://first.example.com/"},
    {"name": "Second", "website": "https://second.example.com/"}
  ],
  "priorities": ["pricing", "features"],
  "callback_url": "http://api:8000/internal/n8n/callback/00000000-0000-4000-8000-000000000001"
}
```

There is no customer ID, API key, recipient or Gmail token in the payload. Callback
URLs come only from backend settings. The bundled workflow additionally requires
the exact `http://api:8000/internal/n8n/callback/{analysis_id}` target. It authenticates
the header and acknowledges promptly with 202; this means receipt, not completion.

Each attempt has a total deadline (default 10 seconds). Only connection failures
and HTTP 429 are retried, up to three attempts, with 1 then 2 seconds of delay.
Read/write/5xx failures may follow accepted work, so they are not retried. Redirects
are disabled. Rejection gives `n8n_rejected`; unreachable/ambiguous transport gives
`n8n_unreachable`. Missing shared secrets gives `n8n_not_configured`. A committed
terminal result always wins over a late dispatch failure.

## Signed callback

POST to the supplied callback URL with `Content-Type: application/json` and
`X-N8N-Signature: sha256=<lowercase hex HMAC-SHA256>`.
Sign the exact UTF-8 body bytes with `N8N_CALLBACK_SECRET`; send those same bytes,
without reserializing them after signing. The body must include `analysis_id`,
which must equal the URL ID. This prevents replay onto another analysis.

A completed callback includes `analysis_id`, `status: "completed"`, optional
`n8n_execution_id`, `report_json`, and `sources`. The full report must match
[`Report`](../app/report_schemas.py), also exported as
[`report.schema.json`](../n8n/report.schema.json). The old M2 transport-only fixture
is no longer valid. A complete synthetic report builder lives in
[`tests/report_factory.py`](../tests/report_factory.py).

Collection supplies up to 100 sources with `url`, `title`, timezone-aware
`fetched_at`, and optional `snippet`. A usable source needs a nonempty snippet;
facts referencing other URLs are removed or marked unavailable, with a limitation.
The backend checks profile identity/order against stored inputs and uses collected
source metadata. Schema/profile failures give `invalid_report` without saved formats.
The backend produces Markdown and escaped HTML from the accepted JSON. Legacy
`report_markdown` is optional and ignored. Total callback size is at most 2 MiB;
unknown fields and private/local source URL syntax are rejected.

Failure example:

```json
{
  "analysis_id": "00000000-0000-4000-8000-000000000001",
  "status": "failed",
  "error_code": "llm_error"
}
```

Failure codes accepted from n8n: `llm_error`, `research_failed`, `n8n_failed`,
`invalid_report`. `n8n_execution_id` is optional in either result. Do not send raw
provider errors or credentials; the API supplies a safe message for each code.

| Condition | Response / effect |
| --- | --- |
| Valid result for running analysis | 200 accepted; atomic completed/failed transition |
| Already completed/failed, or another terminal update wins | 200 ignored; ID-only log |
| Missing or invalid signature | 401; no state change |
| Missing callback secret | 503; no state change |
| Oversized body | 413; no state change |
| Invalid JSON or missing body identity | 400; no state change |
| Body ID differs from path | 409; no state change |
| Queued analysis | 409; no state change |
| Unknown analysis | 404 |
| Signed, correctly bound but invalid result for running analysis | 422; failed with invalid_callback |
| Valid completed envelope but invalid report schema/profile identity | 422; failed with invalid_report |

The callback uses shared HMAC authorization, not a customer bearer key. It resolves
the stored owner internally and uses that owner in the atomic update. Customer
GET routes always filter by authenticated owner and hide other owners with 404.

## Timeouts and durability

Callbacks avoid repeatedly polling n8n and keep a long research run outside the
request lifetime. Missing callbacks still need a deadline: the API reaper fails
stale running rows with `n8n_timeout`. It also fails abandoned queued rows with
`dispatch_timeout`. It handles at most 100 rows per scan and skips locked rows so
multiple API processes can safely run it. Terminal rows are never modified.

Background dispatch is in-process, not durable. Restarting the API can lose queued
work; timeouts give a visible failure, not automatic re-execution or guaranteed
exactly-once inference. A durable outbox/worker is a production follow-up. Resubmit
only when the caller chooses to create a new analysis.

| Setting | Docker API default |
| --- | --- |
| N8N_WEBHOOK_URL | http://n8n:5678/webhook/competitive-analysis |
| INTERNAL_API_BASE_URL | http://api:8000 |
| N8N_REQUEST_TIMEOUT_SECONDS | 10 |
| N8N_MAX_ATTEMPTS | 3 |
| N8N_RETRY_DELAY_SECONDS | 1 |
| ANALYSIS_TIMEOUT_MINUTES | 15 |
| QUEUED_TIMEOUT_MINUTES | 1 |
| REAPER_INTERVAL_SECONDS | 30 |
| REAPER_ENABLED | true (false in dev/tests and bare Settings) |

The two shared secrets are required by Compose, distinct, and at least 32 characters.
Website validation rejects credentials and obvious private/local hosts. The n8n
workflow also restricts websites to DNS names and standard ports, enables native
DNS/IP SSRF protection, and disables redirects for every HTTP node.

Run all checks with `docker compose run --rm dev`. Focused callback checks:
`docker compose run --rm dev python -m pytest tests/test_callbacks.py --no-cov`.
