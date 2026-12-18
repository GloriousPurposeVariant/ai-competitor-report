# Competitive Analysis PoC

A FastAPI backend and one reusable n8n workflow produce evidence-backed
competitor reports and send them through each customer's connected email provider.

**Implementation: M0–M6, including the Docker demo and handoff.** Each customer can
connect their own Gmail or Brevo account and explicitly send a completed report to its saved
recipient. Tokens remain encrypted in the backend; delivery status is separate from
analysis status. Docker tests cover mocked email providers and the real n8n engine
with offline inference fixtures. Live inference and actual provider/inbox
evidence still require the user's accounts. Choose [Gmail OAuth](docs/gmail.md) or
[Brevo API-key setup](docs/brevo.md). Start with the [resumable demo](docs/demo.md)
and read the [implementation note](docs/IMPLEMENTATION_NOTE.md) for design decisions
and production limits. Dedicated test accounts and temporary recipient
inboxes can be used for the PoC; verify actual inbox arrival and sender identity.

## Run the full local stack

Requirements: Git, Docker with Linux containers, and Docker Compose v2 or newer.
No host Python, Node, PostgreSQL or n8n installation is needed.

1. Clone the repository and copy `.env.example` to `.env`.
   PowerShell: `Copy-Item .env.example .env`.
   Bash: `cp .env.example .env`.
2. Put four distinct, randomly generated local secrets in `.env`:
   `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`, `N8N_DB_PASSWORD`, `N8N_ENCRYPTION_KEY`.
   Use at least 32 random bytes for the encryption key, encoded as hex or base64.
   Keep this key stable: n8n uses it to protect persisted credentials.
   Also set `API_KEY_PEPPER` to a separate random secret of at least 32 characters.
   Keep the pepper stable: changing it invalidates all existing customer API keys.
   Set two more distinct random secrets of at least 32 characters:
   `N8N_WEBHOOK_TOKEN` and `N8N_CALLBACK_SECRET` for API/n8n authentication.
3. Build, migrate the application database, then start all services:

   ```sh
   docker compose build api dev
   docker compose run --rm --no-deps dev python -m scripts.prepare_gmail_secrets
   docker compose run --rm api alembic upgrade head
   docker compose up -d --wait
   docker compose ps
   ```

4. Check the API: `curl http://localhost:8000/healthz` returns `{"status":"ok"}`.
   On Windows PowerShell, use `curl.exe` or
   `Invoke-RestMethod http://localhost:8000/healthz`.

5. Create Customer A and Customer B and capture their one-time keys privately.
   PowerShell:

   ```powershell
   New-Item -ItemType Directory -Force .tmp | Out-Null
   docker compose run --rm api python -m scripts.seed_customers | Set-Content -Encoding utf8 .tmp/customer-keys.json
   ```

   Bash: `mkdir -p .tmp`, then
   `docker compose run --rm -T api python -m scripts.seed_customers > .tmp/customer-keys.json`.
   Open the ignored file privately. The command emits each new API key once; exclude this
   output from logs, screenshots and recordings. Repeat runs keep existing keys
   and do not print them again. The database stores only peppered hashes, so lost
   keys cannot be recovered by rerunning the seed command. Key rotation is a later
   administrative feature; do not change the pepper to recover an individual key.

6. Put a saved key in a private terminal/client environment variable, then verify
   that key's identity. Bash example:

   ```sh
   printf 'Authorization: Bearer %s\n' "$CUSTOMER_A_API_KEY" | curl --header @- http://localhost:8000/me
   ```

   PowerShell: `Invoke-RestMethod http://localhost:8000/me -Headers @{Authorization = "Bearer $env:CUSTOMER_A_API_KEY"}`.
   Use Customer B's key to get B's identity. `/me` returns only id, name and created_at.
   Missing or invalid keys return `401`; supplied body/query customer IDs are ignored.
   Use `/docs`' Authorize button or [requests.http](requests.http) for manual checks.

7. Follow [the n8n setup checklist](docs/n8n.md#user-setup-and-ui-checkpoint) to
   configure inference privately, import the workflow and publish its webhook.
8. Connect each customer's sender using [Gmail](docs/gmail.md#google-cloud-setup-checkpoint)
   or [Brevo](docs/brevo.md). Different customers may choose different providers.
   Each customer has one active connection; connecting another replaces the previous one.
9. Follow the [Docker demo](docs/demo.md) to generate one customer's report or run
   the full A/B walkthrough, review all formats, and explicitly send using saved IDs.

The protection-key helper in step 3 supports both email providers despite its legacy
name. It fills missing encryption/OAuth-state secrets without replacing existing values.

API docs: <http://localhost:8000/docs>. n8n: <http://localhost:5678>.
`/healthz` checks API liveness, not whether downstream services are available.

Only loopback API/n8n ports are published; PostgreSQL stays on the Docker network.
Optional `API_PORT` and `N8N_PORT` overrides are listed in `.env.example`.
Stop with `docker compose down`; named volumes preserve the data. Database users
are initialized on the first empty-volume startup. Editing a password in `.env`
does not rotate an existing database password. Do not remove volumes to troubleshoot
credentials unless their stored data is disposable.

## Run checks in Docker

```sh
docker compose build dev
docker compose run --rm dev
docker compose run --rm --no-deps dev ruff check .
docker compose run --rm --no-deps dev ruff format --check .
docker compose run --rm --no-deps dev mypy --no-incremental app scripts migrations
docker compose run --rm --no-deps dev python scripts/check_n8n_export.py --require-export
docker compose run --rm --no-deps dev python -m scripts.export_report_schema --check
docker compose run --rm --no-deps dev python -m scripts.build_workflow --check
docker run --rm --pull never --entrypoint node -v "${PWD}:/workspace:ro" -w /workspace docker.n8n.io/n8nio/n8n:3.6.6 --test tests/n8n/*.test.cjs
docker compose run --rm --no-deps dev gitleaks git --redact /workspace
docker compose run --rm --no-deps dev pre-commit run --all-files
```

The default dev command runs pytest with PostgreSQL and requires at least 80%
app coverage. `coverage.xml` is written locally and ignored by Git. Model/auth tests
use freshly migrated temporary schemas; they do not reset public application tables.
Migration tests also verify downgrade/upgrade and model parity. When dependencies change, rebuild `dev`.
The development service mounts the checkout so source edits are immediately visible.

To enable Docker-based checks on every local commit:

```sh
git config core.hooksPath .githooks
```

Run commits from the host. The Git hook invokes tools inside Docker; the dev image
does not mount the Docker socket. The first pre-commit run downloads its generic
file-check hooks. The pinned Ruff and gitleaks tools are already in the dev image.

## Try the analysis API

Use [requests.http](requests.http) with your private customer key. `POST /analyses`
requires a company name and website or description, exactly two named competitors
with public HTTP(S) URLs, optional priorities, and a valid recipient email.
It returns `202 {"analysis_id":"...","status":"queued"}`. The background task
commits `running` before dispatch; poll `GET /analyses/{analysis_id}` for the result.
The recipient is fixed at creation and never sent to n8n.

After completion, status includes JSON/Markdown and `delivery_status`. Retrieve a
specific format with `GET /analyses/{analysis_id}/report?format=json|markdown|html`.
Other customers receive 404; unfinished reports return 409. All three formats use
the same validated report, including comparison tables, sources, limitations and
explicit fact/interpretation labels. Email remains `not_requested` until you call
`POST /analyses/{analysis_id}/deliveries`. No recipient or connection override is
accepted. Poll `GET /analyses/{analysis_id}/deliveries` for the result and
provider message ID. See [Gmail delivery](docs/gmail.md#send-a-completed-report) or
[Brevo delivery](docs/brevo.md#4-send-and-verify-the-demo).

Import and publish the workflow before submitting an analysis; otherwise the
unregistered webhook produces `failed` with `n8n_rejected`. Replace the reserved
example domains in `requests.http` with canonical public company URLs. Research
skips redirects, blocked pages and sites whose robots rules prevent collection.
To demonstrate the down-service failure, run `docker compose stop n8n`, submit a
new analysis, and poll for `n8n_unreachable`; then run `docker compose start n8n`.
The [offline workflow checks](docs/n8n.md#offline-engine-checks) cover A/B reports,
one repair, quota failures, blocked sites and isolation without inference credentials.

The API's timeout reaper runs every 30 seconds by default. It fails running work
after 15 minutes (`n8n_timeout`) and abandoned queued work after one minute
(`dispatch_timeout`). In-process background tasks are not a durable queue: an API
crash can lose a dispatch. Recovery marks it failed; it never starts duplicate
inference automatically. See the [callback contract](docs/N8N_CONTRACT.md) for
payloads, signature rules, retry limits and settings.

## Architecture and configuration

```mermaid
flowchart LR
    Customer --> API[FastAPI]
    API <--> AppDB[(Application database)]
    API -->|Authenticated webhook| Workflow[n8n: one reusable workflow]
    Workflow <--> N8nDB[(n8n database)]
    Workflow -->|Public evidence| LLM[Configured inference provider]
    LLM -->|Structured result| Workflow
    Workflow -->|Signed callback| API
    API -->|Owner's selected connection| Email[Gmail or Brevo API]
    Email --> Recipient[Fixed report recipient]
```

PostgreSQL provides separate databases and users for the API and n8n. The n8n
database user cannot connect to the application database. Customer email credentials
belong only to the backend. See [design decisions](docs/DECISIONS.md).

Customer API keys have a UUID locator and a random 256-bit secret. Authentication
uses a constant-time HMAC-SHA256 comparison with `API_KEY_PEPPER`; the locator alone
does not authenticate. Composite foreign keys bind deliveries to the same customer's
analysis and connection and to the analysis's fixed recipient. Analysis and delivery
states are separate. Email failures leave the completed report available.

Inference uses `LLM_PROVIDER` (`gemini` or `anthropic`), `LLM_MODEL`, and
`LLM_API_KEY`. Configure a model available through your account, including your
available Gemini free-tier access. Quota failures surface without changing providers.
The report contract stays independent of the provider and model.

`.env.example` intentionally has no values. Never share `.env`, rendered
`docker compose config` output, or tokens in screenshots/logs. n8n receives only
its database credentials, its own encryption key, shared webhook/callback secrets
and explicitly listed inference configuration. Customer API keys, the API-key pepper
and email-provider credentials must never be passed to n8n.
Workflow environment access is enabled for this local, trusted-editor PoC.

## Errors and diagnostics

API errors use `{ "error_code": "...", "message": "..." }` with the appropriate HTTP
status. Each response includes a generated `X-Request-ID`. JSON application logs link
requests, analyses and deliveries without logging credentials, query strings or reports.
Read the [failure-demo and recovery guide](docs/reliability.md) for n8n outages, invalid
inference credentials, revoked email access, timeout behavior and isolated A/B tests.

## CI and image publishing

Every push and PR runs Ruff lint/format, mypy, pytest with PostgreSQL 16 and
coverage, a full-history gitleaks scan, export/schema drift checks, JavaScript tests
and a runtime Docker build. It also imports and executes the workflow in pinned
n8n with offline pages and both provider adapters. No live provider key is needed.
Downloading the pinned n8n image gets up to three attempts for transient registry
failures. Tests themselves run once and still fail the job on any test failure.

Main-branch and tag pushes run the checks again for that exact revision before
publishing `ghcr.io/gloriouspurposevariant/ai-competitor-report` with full commit
SHA and `latest` tags. GitHub's automatic token provides registry access.
This publishes an image only. There is no deployment step.

**Branch protection:** configure `main` to require the `quality` CI check and PR
review before merge. The repository contains the workflow; branch-protection
settings are managed in GitHub and are not changed by this bootstrap.

## Review and milestones

One milestone per branch/PR. One focused feature per Conventional Commit, normally
at most five files; generated lockfiles are separate. Every commit has a
[build-log entry](docs/BUILD_LOG.md) explaining what changed, why, and how to check.
[AGENTS.md](AGENTS.md) makes the same instructions available to any coding assistant.

| Milestone | Scope |
| --- | --- |
| M0 | Docker bootstrap, health endpoint, checks and CI/CD |
| M1 | Models, migrations and customer API keys |
| M2 | Analysis endpoints, n8n dispatch, signed callbacks and timeouts |
| M3 | Reusable research workflow, LLM adapters and validated reports |
| M4 | Per-customer Gmail/Brevo connections and report delivery |
| M5 | Failure demonstrations, logging and isolation tests |
| M6 | Complete setup, A/B demo and implementation note |

Wait for the user's merge confirmation before starting the next milestone.
