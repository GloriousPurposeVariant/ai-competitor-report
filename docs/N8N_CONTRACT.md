# API and n8n contract (M2)

This contract is provider independent. M2 tests n8n with respx; the actual reusable
research workflow and strict report/evidence schema are delivered in M3. No LLM
or Google credentials are needed for the M2 checks.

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
URLs come only from backend settings. The workflow must authenticate the header
and acknowledge promptly with 2xx; this acknowledges receipt, not completion.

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

Completed transport example (the report below is only a transport fixture):

```json
{
  "analysis_id": "00000000-0000-4000-8000-000000000001",
  "status": "completed",
  "n8n_execution_id": "42",
  "report_json": {"summary": "Transport fixture; no research performed"},
  "report_markdown": "# Transport fixture\nNo research performed.",
  "sources": []
}
```

M2 requires nonempty report JSON, nonempty Markdown (up to 256,000 characters),
and up to 100 sources with `url`, `title`, timezone-aware `fetched_at`, and optional
`snippet`. Sources must use public HTTP(S) URLs. Total callback size is at most
2 MiB. Unknown fields are rejected; HTML is generated from escaped Markdown in
the backend. M3 replaces the loose report object with the assignment's full
Pydantic report schema and checks facts against collected evidence.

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
Website validation rejects credentials and obvious private/local hosts. DNS
resolution and redirect checks belong at fetch time in the M3 research workflow.

Run all checks with `docker compose run --rm dev`. Focused callback checks:
`docker compose run --rm dev python -m pytest tests/test_callbacks.py --no-cov`.
