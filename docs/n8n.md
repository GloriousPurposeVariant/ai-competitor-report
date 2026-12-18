# Research workflow

`n8n/competitive_analysis.workflow.json` is the single importable workflow for all
customers. The API passes only research inputs, an analysis ID and its fixed
callback URL. No customer key, owner ID, recipient or Gmail credential enters n8n.
Customer ownership stays in the backend. Separate inputs produce separate reports
through the same graph; no customer-specific workflow or n8n credential is needed.

## User setup and UI checkpoint

1. Complete the Docker, local secret and migration steps in the README. For live
   inference, put `LLM_PROVIDER`, `LLM_MODEL` and `LLM_API_KEY` in your ignored `.env`.
   Choose `gemini` or `anthropic` and a model supporting structured JSON output in
   your account. Use your available free access if desired; do not paste keys into
   chat or workflow nodes. There is no automatic paid-provider fallback.
2. Run `docker compose up -d --wait`. After editing inference configuration, run
   `docker compose up -d --wait n8n` to recreate n8n with the new environment.
   Open <http://localhost:5678> and create your local owner account if prompted.
3. In the n8n UI, use the workflow menu's **Import JSON** option to import
   `n8n/competitive_analysis.workflow.json`. Confirm that the **Competitive analysis**
   workflow shows all 37 nodes. Review its settings, save it, and publish it.
   Set the execution timeout to 600 seconds and disable saving successful, failed
   and manual execution data and execution progress. UI import may omit these
   workflow settings; Compose also applies the timeout and retention defaults.
   It must use the production
   webhook path `competitive-analysis`, with execution-data saving disabled.
   The workflow authenticates `X-Webhook-Token` in its first Code node and returns
   202 only for accepted input. The editor's temporary test webhook is not used.
4. If you edit the workflow, export it to an ignored `.tmp/` file for review.
   Do not pin input/output data or replace environment expressions with secrets.
   Reconcile changes with the assembler and tests before replacing the tracked export.
5. Run the [Docker demo](demo.md) with public company URLs and a recipient inbox.
   Inference and email are separate operations; offline tests do not prove either
   live model access or inbox delivery.

## Gemini key setup

1. Open [Google AI Studio's API-key page](https://aistudio.google.com/apikey), choose
   a project and create an API key. Complete any account/project verification
   Google requests. See the [official key guide](https://aistudio.google.com/docs/api-key).
2. If you want free inference, confirm your project and selected model have free-tier
   access in the [current pricing table](https://aistudio.google.com/docs/pricing).
   Quotas and availability depend on your account; a key alone does not guarantee it.
3. In the private `.env`, set `LLM_PROVIDER=gemini`, `LLM_MODEL` to a model available
   to your project with structured output support, and `LLM_API_KEY` to your key.
   Copy the exact model ID from the [model catalog](https://aistudio.google.com/docs/models).
   No model ID is hard-coded in this application.
4. Run `docker compose up -d --no-deps --wait n8n` to apply the settings.

For a model supporting thinking levels, optionally set `GEMINI_THINKING_LEVEL=low`
for this bounded demo. Blank keeps the provider default. Supported levels depend
on the model; see [Google's thinking controls](https://aistudio.google.com/docs/thinking).
Hydrogen defaults to high thinking, which can spend the output/time budget before
returning a report. This setting is Gemini-specific; the report contract and
Anthropic adapter stay unchanged. Reimport/publish the updated workflow if upgrading
from an older export, then recreate n8n to apply the environment value.

Anthropic uses the same three variables with `LLM_PROVIDER=anthropic` and your
account's model/key. There is no paid fallback, automatic quota purchase or provider
switch. A malformed-output repair can consume one additional inference request.

Keep `INTERNAL_API_BASE_URL` at its default `http://api:8000` for this export. The
workflow accepts exactly that callback host/path plus the supplied analysis ID.
Changing the Compose service name requires matching workflow and SSRF settings.

## Graph and failure behavior

```mermaid
flowchart TD
    Hook[Webhook and shared-header check] --> Accept[Validate input and acknowledge]
    Accept --> Robots[Fetch robots.txt for each company]
    Robots --> Pages[Plan allowed pages and wait politely]
    Pages --> Extract[Fetch pages and strip HTML]
    Extract --> Evidence[Bounded evidence bundle]
    Evidence --> Provider[Configured Gemini or Anthropic request]
    Provider --> Parse[Parse and check report shape]
    Parse -->|Malformed output: once| Repair[Same provider repair request]
    Repair --> Result[Sign result or safe failure]
    Parse -->|Valid or unrecoverable| Result
    Evidence -->|No readable evidence| Result
    Result --> API[HMAC callback]
    API --> Validate[Validate schema, profiles and source membership]
    Validate --> Render[Persist JSON, Markdown and escaped HTML]
```

Research uses native HTTP Request and HTML nodes. The Code helpers in `n8n/code/`
handle validation, robots rules, evidence, provider envelopes and signatures. The
workflow assembler embeds these tested helpers so each change can be reviewed
without reading a large JSON string. The graph has one repair branch and no loop
that can repeat inference indefinitely.

Gemini uses `generateContent` with `responseJsonSchema`; Anthropic uses Messages
with `output_config.format`. Their response envelopes become the same report JSON.
The model is an explicit environment choice. HTTP errors, quota exhaustion, refusal
and truncated output fail with `llm_error`; malformed JSON/shape gets one repair
attempt, then `invalid_report`. No evidence gives `research_failed`. Unexpected
Code transform errors produce `n8n_failed` where a callback remains possible.
The backend's deadline handles executions that never return a callback.

Provider calls have a 240-second timeout and no HTTP retries. A repair is another
inference call to the same provider. The workflow and Compose default both set a
10-minute deadline, including when UI import omits the workflow setting; the
backend times out running analyses after 15 minutes by default. Signed callbacks
may retry three times because terminal callback handling is idempotent. Provider
errors and keys are never copied into the callback.
The four-minute inference limit accommodates slower structured reports; research
and callback requests retain their shorter ten-second limit. The overall workflow
deadline still applies to research plus both possible inference calls.

The API waits 10 seconds for the initial webhook acknowledgement by default. On a
busy Docker host, a cold n8n worker can exceed that even while `/healthz` is healthy.
Set `N8N_REQUEST_TIMEOUT_SECONDS=30` in `.env` and recreate the API if needed.
An acknowledgement timeout is uncertain: inspect the previous execution before
starting another analysis. The API never blindly retries that timeout.

## Evidence and report limits

- Check `robots.txt` before each site's pages. Apply matching bot groups and the
  longest Allow/Disallow rule; allow wins ties. Missing robots (404/410) permits
  the small page set. Redirects, unavailable robots and malformed responses skip
  the site. Crawl delays above five seconds skip that site to bound the run.
- Fetch the supplied company page plus `/pricing`, `/features`, `/product`,
  `/customers`, `/about` and `/blog`. Use `CompetitorReportBot/0.1`, at least a
  one-second delay, and serial requests. No login, paywall bypass or browser JS.
- Skip page redirects and unsuccessful responses. Use canonical URLs including
  the correct `www` host. Disabling redirects also means some legitimate sites
  supply less evidence. Native n8n DNS/IP protection blocks private addresses;
  only the fixed `api` callback hostname is allowed onto the private network.
- Limit HTML passed to extraction to 250,000 characters, excerpts to 2,500 per
  page and 6,000 per company. Remove scripts, styles, navigation, forms and footers.
  HTTP bodies are buffered before these caps; a streaming download-size limit is
  a production follow-up. The total evidence text budget is 18,000 characters.
- Retain source URL, title, fetch time and excerpt. A description-only customer
  has no fetched company evidence; its description is explicitly unverified context.
  A run can complete with partial evidence and must disclose the gaps.
- The PoC uses official-site paths only. Optional search API and RSS discovery
  are not implemented; dynamic pages, bot protection and uncommon paths can leave
  information unavailable. No additional service credentials are required.

The report requires three profiles in request order and all eight comparison
dimensions. Unknown values are `unavailable`. Factual cells need collected URLs;
unsupported facts are removed or marked unavailable and a limitation is added.
Source metadata comes from collection, not model-generated titles/timestamps.
An existing URL does not prove a claim is true: semantic evidence review remains
necessary. Executive/profile summaries and recommendations are explicitly labeled
AI interpretation. Page excerpts and prior model output are treated as untrusted
data in the prompt.

The backend renders Markdown and escaped HTML from the validated Pydantic report.
This keeps all formats consistent and prevents the provider from supplying active
HTML. Report HTML is served with a restrictive content security policy. The complete
schema is in `app/report_schemas.py`, exported to `n8n/report.schema.json`.

## Editing and checks

After a report schema or helper/graph edit, rebuild both generated artifacts:

```sh
docker compose run --rm --no-deps dev python -m scripts.export_report_schema
docker compose run --rm --no-deps dev python -m scripts.build_workflow
docker compose run --rm --no-deps dev python -m scripts.export_report_schema --check
docker compose run --rm --no-deps dev python -m scripts.build_workflow --check
docker compose run --rm --no-deps dev python scripts/check_n8n_export.py --require-export
docker run --rm --entrypoint node -v "${PWD}:/workspace:ro" -w /workspace docker.n8n.io/n8nio/n8n:3.6.6 --test tests/n8n/*.test.cjs
```

Do not overwrite the source export with an unreviewed UI download. Inspect it for
credentials/pinned data, reconcile functional edits with the helper/assembler,
rebuild and run the same tests. Record the UI round-trip in the build log.

## Offline engine checks

These use actual n8n HTTP, HTML, Code, branch and callback nodes. Only public pages
and inference endpoints are local fixtures. No real credentials, public research
requests or paid inference are used. A disposable environment is generated without
printing secrets. Do not import its workflow or overlay into your real stack.

PowerShell, from the repository root:

```powershell
docker build --target development -t competitor-dev .
docker run --rm -v "${PWD}:/workspace" competitor-dev python -m scripts.prepare_workflow_test
function workflowCompose {
    docker compose --env-file .tmp/workflow-test.env -p workflow-local -f docker-compose.yml -f tests/docker-compose.workflow.yml @args
}
workflowCompose build api dev workflow-fixture
workflowCompose run --rm api alembic upgrade head
workflowCompose up -d --wait api n8n workflow-fixture
workflowCompose exec -T n8n n8n import:workflow --input=/workflow-test/offline.workflow.json
workflowCompose exec -T n8n n8n publish:workflow --id=CompetitivePoC01
workflowCompose run --rm dev python -m tests.workflow_smoke
$env:TEST_LLM_PROVIDER = 'anthropic'
workflowCompose up -d --wait n8n
workflowCompose run --rm dev python -m tests.workflow_smoke --quick --provider anthropic
Remove-Item Env:TEST_LLM_PROVIDER
# Removes only this disposable test project's containers and named volumes.
workflowCompose down --volumes
```

The full smoke check covers Customer A and B, all report formats, cross-owner 404s,
one successful repair, quota failure without retry, two malformed generations,
robots blocking, private DNS blocking and a redirect to a private host. It verifies
research requests contain no authentication headers and strips script text before
inference. The second run verifies the Anthropic branch. Delivery remains
`not_requested`; no live email or inference is demonstrated by these fixtures.

## Local runtime boundaries

Only trusted people should edit this local n8n instance: workflow environment
access is enabled for the inference/shared keys. Execution-data persistence is
disabled in the product stack. The synthetic test copy enables saved executions
inside its disposable database for diagnosis. Do not enable that setting for real
customer data without reviewing retention and secret exposure.

Production workflow concurrency is one to limit provider pressure. Queued work
still shares the backend deadline, so this PoC is not a high-volume job service.
The pinned n8n image warns that PostgreSQL 16 is in compatibility mode and that its
internal JavaScript task runner is deprecated. Both were exercised in Docker;
PostgreSQL 16 remains the agreed assignment stack. External runners, stronger
process isolation, durable dispatch and streaming response caps are follow-ups.
