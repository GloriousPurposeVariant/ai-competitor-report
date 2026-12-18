# Errors, diagnostics and failure demonstrations

The API runs background work in the API process. Database transitions prevent two
workers from claiming the same job, and the timeout reaper recovers abandoned work.
This is a bounded PoC design, not a durable distributed job queue.

## Public errors and request IDs

Every API error uses this shape, including authentication, validation and unexpected
failures. HTTP status codes remain meaningful; errors are not returned as HTTP 200:

```json
{"error_code":"invalid_api_key","message":"Invalid API key."}
```

The API generates an `X-Request-ID` for each request. Supplied request IDs are ignored.
Use the returned ID when reporting a failure. Responses use `Cache-Control: no-store`.
Validation errors omit the submitted values and field names. Unknown exceptions use
`internal_error` without a traceback, SQL statement or provider response body.

An accepted job is different from an HTTP error. `POST /analyses` returns 202;
`GET /analyses/{id}` returns the saved status and `error_code`/`error_message` if the
job later fails. Deliveries have their own status and error fields. A completed
analysis remains readable when email delivery fails.

## Read the Docker logs

```sh
docker compose logs --since 10m api
```

Application logs are JSON events. Request events contain the method, registered
route template, status, duration and request ID. Unknown URL paths and query strings
are omitted. Lifecycle events add analysis/delivery IDs and known error codes.
Creation and outcome events are emitted after successful database commits.

Background tasks inherit their initiating request ID. n8n callbacks receive a new
request ID and retain the analysis ID. Timeout events have no initiating request ID;
use their analysis/delivery ID to locate the earlier events.

Credential fields are recursively redacted. Only explicitly allowed diagnostic
fields reach JSON output. Arbitrary messages, exception text, Authorization headers,
OAuth query values, provider bodies, recipients and report content are omitted.
Unstructured library messages appear as `unstructured_log`; the tradeoff is reduced
third-party diagnostics. Raw Uvicorn access logging remains disabled.

## Deterministic checks without live credentials

Use a disposable Compose project so its database and services are separate from the
configured demo. Run these PowerShell commands from the repository:

```powershell
docker compose run --rm --no-deps dev python -m scripts.prepare_workflow_test
docker compose --env-file .tmp/workflow-test.env -p reliability-check build dev
docker compose --env-file .tmp/workflow-test.env -p reliability-check up -d --wait postgres
docker compose --env-file .tmp/workflow-test.env -p reliability-check run --rm dev python -m pytest tests/test_end_to_end_isolation.py tests/test_analysis_jobs.py tests/test_delivery_jobs.py tests/test_brevo_connections.py tests/test_reaper.py tests/test_delivery_reaper.py --no-cov
docker compose --env-file .tmp/workflow-test.env -p reliability-check stop postgres
```

These tests use real PostgreSQL and API routes, with mocked provider HTTP and signed
synthetic research callbacks. They cover A/B ownership, private reports, fixed
recipients, separate credentials, revoked access, duplicates and uncertain delivery.
They make no live inference or email calls. CI separately runs the real n8n workflow
against offline research/inference fixtures for both Gemini and Anthropic, including
quota, invalid report, blocked-site and private-address failures.

## Optional manual failure demonstration

Use test accounts and public/synthetic research. Save changed configuration privately
and restore it after each case. These steps deliberately interrupt the local demo;
they are instructions, not actions performed automatically by this document.

### n8n unavailable

1. Run `docker compose stop n8n`.
2. Submit a new analysis using the authenticated request in `requests.http`.
3. Poll its detail endpoint. After bounded dispatch attempts, expect analysis
   `failed` with `n8n_unreachable`, and delivery `not_requested`.
4. Run `docker compose up -d --no-deps --wait n8n` to restore service.
5. Submit a new analysis. The previous failed record remains terminal for inspection.

### Invalid inference credential

1. Preserve the current `LLM_API_KEY` privately. Set `LLM_API_KEY=invalid` in `.env`.
2. Run `docker compose up -d --no-deps --wait n8n` to apply the configuration.
3. Submit a new analysis with public websites that the research workflow can access.
4. If research succeeds, the provider rejects inference and the analysis becomes
   `failed` with `llm_error`. No email is queued and no alternative provider is tried.
   If research fails first, expect `research_failed` instead.
5. Restore the credential and recreate n8n with the same command. Use a new analysis.

### Revoked email credential

1. Prepare a completed test report and a dedicated disposable email credential.
2. For Brevo, connect that key and verified sender, then revoke only that test key
   in Brevo. For Gmail, revoke the app's access on the dedicated Google test account.
3. Explicitly request delivery of the completed report. Expect delivery `failed`
   with `email_auth_failed`, connection `error`, and analysis still `completed`.
4. The report remains accessible. Connect a valid credential before requesting a new
   delivery. Revoked provider credentials cannot be restored by rerunning the app.

### Interrupted or uncertain email send

The automated tests inject an uncertain provider outcome. Expect
`email_delivery_unknown`; another delivery request is rejected with
`delivery_outcome_unknown`. Do not force a retry by editing database rows. Check the
provider's history and the recipient inbox before deciding how to recover manually.

Queued deliveries that never started can expire as `email_dispatch_timeout` and
allow a fresh explicit request. Once sending has begun, a timeout is treated as
uncertain. A provider message ID proves acceptance, not inbox arrival.

## Remaining production work

General customer onboarding, customer-key rotation/revocation, rate limits, a durable
worker queue, secret-manager integration and a reviewed recovery process remain
outside this milestone. A/B are demo seed records, not a hard-coded limit in the API.
Files such as `.env.brevo-a` are private local setup inputs, not a server-side registry
of customer credentials. The database retains only customer-key hashes and encrypted
email credentials. Keep the application's pepper and encryption key stable.
