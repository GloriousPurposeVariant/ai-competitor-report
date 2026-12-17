# Competitive Analysis PoC

A FastAPI backend and one reusable n8n workflow will produce evidence-backed
competitor reports and send them through each customer's own connected Gmail.

**Current milestone: M0, bootstrap only.** Docker, `/healthz`, settings, tests and
CI/CD are implemented. Customer authentication, analysis, inference, workflow
export and Gmail delivery arrive in M1-M6. No live external credentials are needed
to run M0.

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
3. Start the services:

   ```sh
   docker compose up --build -d --wait
   docker compose ps
   ```

4. Check the API: `curl http://localhost:8000/healthz` returns `{"status":"ok"}`.
   On Windows PowerShell, use `curl.exe` or
   `Invoke-RestMethod http://localhost:8000/healthz`.

API docs: <http://localhost:8000/docs>. n8n: <http://localhost:5678>.
The n8n owner account and workflow setup will be handled with a checklist in M3.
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
docker compose run --rm --no-deps dev mypy app scripts
docker compose run --rm --no-deps dev python scripts/check_n8n_export.py
docker compose run --rm --no-deps dev gitleaks git --redact /workspace
docker compose run --rm --no-deps dev pre-commit run --all-files
```

The default dev command runs pytest with PostgreSQL and requires at least 80%
app coverage. `coverage.xml` is written locally and ignored by Git. The database
smoke test uses a temporary table. When dependencies change, rebuild `dev`.
The development service mounts the checkout so source edits are immediately visible.

To enable Docker-based checks on every local commit:

```sh
git config core.hooksPath .githooks
```

Run commits from the host. The Git hook invokes tools inside Docker; the dev image
does not mount the Docker socket. The first pre-commit run downloads its generic
file-check hooks. The pinned Ruff and gitleaks tools are already in the dev image.

## Architecture and configuration

```mermaid
flowchart LR
    Customer --> API[FastAPI]
    API <--> AppDB[(Application database)]
    API -->|Webhook: M2| Workflow[n8n: one workflow in M3]
    Workflow <--> N8nDB[(n8n database)]
    Workflow -->|Public evidence| LLM[Configured inference provider]
    LLM -->|Structured result| Workflow
    Workflow -->|Signed callback: M2| API
    API -->|Owner's connection: M4| Gmail[Gmail API]
    Gmail --> Recipient[Fixed report recipient]
```

PostgreSQL provides separate databases and users for the API and n8n. The n8n
database user cannot connect to the application database. Future customer tokens
belong only to the backend. See [design decisions](docs/DECISIONS.md).

Inference will use `LLM_PROVIDER` (`gemini` or `anthropic`), `LLM_MODEL`, and
`LLM_API_KEY` in M3. Your available Gemini free-tier access can be configured;
quota failures will be surfaced without automatically switching to paid inference.
The report contract stays independent of the provider and model.

`.env.example` intentionally has no values. Never share `.env`, rendered
`docker compose config` output, or tokens in screenshots/logs. n8n receives only
its database credentials, its own encryption key and explicitly listed inference
configuration. Customer API keys and Gmail tokens must never be passed to n8n.
Workflow environment access is enabled for this local, trusted-editor PoC.

## CI and image publishing

Every push and PR runs Ruff lint/format, mypy, pytest with a PostgreSQL 16 service
and coverage, a full-history gitleaks scan, the n8n export checker, and a runtime
Docker build. The tools run in the same development image used locally.
There is no workflow export until M3; the checker reports that explicitly.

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
| M4 | Per-customer Gmail OAuth and report delivery |
| M5 | Failure demonstrations, logging and isolation tests |
| M6 | Complete setup, A/B demo and implementation note |

Wait for the user's merge confirmation before starting the next milestone.
