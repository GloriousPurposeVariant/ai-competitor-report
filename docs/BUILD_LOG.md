# Build log

Entries accompany the commit they describe. Commands run from the repository root.

### docs: record the review workflow and architecture decisions
- What: Added `AGENTS.md`, `docs/DECISIONS.md`, and this build log.
- Why: Preserve small-commit review rules and Docker/provider independence for any
  contributor or coding assistant. Separate planned features from implemented ones.
- How to check: `git diff --check`; read the working agreement and decision notes.
  Documentation only; no executable application exists at this commit.

### feat: bootstrap the API with a public liveness endpoint
- What: Added the Python package, dependency/check configuration and `/healthz`
  with an HTTP test. Target Python 3.12 and require at least 80% app coverage.
- Why: Start with a runnable, testable slice. Liveness does not depend on Google,
  n8n or PostgreSQL; their availability is handled by later feature endpoints.
- How to check: In the Python 3.12 uv container, run `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`, and `uv build`.

### chore: lock Python dependencies for repeatable builds
- What: Added the generated `uv.lock` separately from handwritten application code.
- Why: Docker and CI resolve identical dependency versions; isolate generated
  dependency metadata so the preceding API commit stays easy to review.
- How to check: `uv sync --locked` followed by `uv run --locked pytest` in the
  Python 3.12 container. The locked dependencies passed all bootstrap checks.

### feat: add validated settings and an empty environment template
- What: Added `app/config.py`, configuration tests, and `.env.example` with names
  only. Provider/model are configurable; secret fields use Pydantic `SecretStr`.
- Why: Establish one settings contract without needing live inference or Google
  credentials. Permit other Compose service variables in the shared local file.
- How to check: Run `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`, and `uv run pytest` inside the Python 3.12 container.

### chore: exclude local secrets and normalize container files
- What: Added `.dockerignore`, `.gitattributes`, and local environment/temp ignores.
- Why: Keep secrets and generated artifacts out of both Git and image layers.
  LF endings make shell scripts portable between Windows checkout and Linux Docker.
- How to check: `git check-ignore .env .env.local .tmp/example`; `git diff --check`.
  Existing five application tests and the package build remain green.

### feat: run the API PostgreSQL and n8n in Docker Compose
- What: Added runtime/development image stages, the full Compose stack, and a
  database initialization script with separate app/n8n owners and databases.
- Why: Host Python/Node are unnecessary. The runtime uses a non-root user, only
  local API/n8n ports are published, and n8n cannot connect to the app database.
- How to check: Fill the four infrastructure variables in `.env`, then run
  `docker compose up --build -d --wait` and `docker compose run --build --rm dev`.
  Open `http://localhost:8000/healthz` and `http://localhost:5678/healthz`.

### test: verify PostgreSQL transactions and JSONB in containers
- What: Added a real PostgreSQL smoke test, enabled by `TEST_DB_HOST` in Compose/CI.
- Why: Verify the selected database and driver rather than substituting SQLite.
  Temporary tables disappear on commit; the test does not modify application data.
- How to check: `docker compose run --rm dev python -m pytest tests/test_postgres.py --no-cov`.
  The PostgreSQL smoke check passes; app coverage remains 100%.

### feat: reject embedded credentials in n8n workflow exports
- What: Added `scripts/check_n8n_export.py` and 14 tests for safe references,
  literal secrets, credential objects, pinned data, invalid JSON and redacted errors.
- Why: Workflow exports are reviewable source code, not a place to save execution
  data or tokens. This structural check complements gitleaks; it cannot prove that
  arbitrary JavaScript or obfuscated strings contain no secrets.
- How to check: `docker compose run --rm dev python scripts/check_n8n_export.py`;
  `docker compose run --rm dev python -m pytest tests/test_n8n_export.py --no-cov`.
  No export is expected until M3; `--require-export` makes a missing export fail.

### chore: run pre-commit checks through the development container
- What: Added Ruff, gitleaks, export, end-of-file, JSON and YAML hooks. The dev
  image includes gitleaks and Git; `.githooks/pre-commit` invokes Docker Compose.
- Why: Contributors need only Git and Docker. Use the same locked Ruff as CI,
  and keep development utilities out of the runtime image. Gitleaks mistook the
  variable name after an empty dotenv assignment for a secret; the allowlist
  matches only that exact name in `.env.example`, never a credential value.
- How to check: `docker compose build dev`, then
  `docker compose run --rm --no-deps dev pre-commit run --all-files`.
  Opt in locally with `git config core.hooksPath .githooks` after creating `.env`.

### chore: pin the current PostgreSQL 16 maintenance release
- What: Updated the Compose image from 16.11 to 16.16 after checking upstream releases.
- Why: Keep PostgreSQL 16 as requested while including its maintenance fixes.
  Reference: https://www.postgresql.org/docs/release/16.16/
- How to check: `docker compose up -d --wait`, then `docker compose run --rm dev`.
  The real PostgreSQL transaction/JSONB test must pass on the updated container.

### ci: check every push and pull request in Docker
- What: Added `.github/workflows/ci.yml` with pinned Actions, PostgreSQL 16.16,
  lint/format, mypy, pytest/coverage artifact, history scan, export check and image build.
- Why: Reuse the local dev image and exercise real PostgreSQL. The ephemeral CI
  database uses trust authentication on runner loopback; no stored CI password.
- How to check: `actionlint`; push the branch and inspect its `CI / quality` job.
  Equivalent local checks pass with 20 tests and 100% coverage of the M0 app.

### ci: publish verified main and tag images to GHCR
- What: Added `.github/workflows/release.yml`, reusing CI before publishing the
  runtime image with full commit SHA and `latest` tags.
- Why: Publish only after that revision passes checks. Use GitHub's automatic
  package token; no registry password in repo settings and no deployment step.
- How to check: `actionlint`; after merge, inspect the `Release` workflow and GHCR
  package. Publishing is intentionally not executed from this feature branch.

### docs: explain Docker setup checks and milestone boundaries
- What: Expanded `README.md` and added `requests.http` with the implemented public
  endpoints. Documented local secrets, Docker-only checks/hooks, inference settings,
  CI/CD, branch protection, and the remaining milestones.
- Why: A reviewer can run M0 without host Python or live API credentials and can
  distinguish working bootstrap features from planned analysis/email integration.
- How to check: Follow README from a fresh checkout; run `docker compose up --build
  -d --wait`, `docker compose run --build --rm dev`, and the public HTTP requests.
  Review the build log alongside the individual commits.

### chore: add the async database and migration dependencies
- What: Added SQLAlchemy 2.0 and Alembic, and moved asyncpg into runtime dependencies.
  Updated the lockfile in the same commit so locked Docker builds remain valid.
- Why: The API and migration commands both need the PostgreSQL driver in their
  runtime image. Limit SQLAlchemy to the agreed 2.0 series.
- How to check: `docker compose build dev api`; run the existing suite with
  `docker compose run --rm dev` and the Ruff/mypy commands from README.

### feat: manage async database sessions through the API lifespan
- What: Added a redacted database URL builder, async engine/session dependency,
  and startup/shutdown lifecycle. Added PostgreSQL settings and lifecycle tests.
- Why: Each request gets its own session; uncommitted work rolls back on close.
  SQL parameter values stay out of exceptions. Liveness does not open a DB connection.
- How to check: `docker compose run --rm dev`; 23 tests pass with 100% app coverage.
  Ruff, mypy and the runtime dependency build pass.

### feat: model customers and their email connections
- What: Added customer and Gmail connection models with unique key hashes,
  owner foreign keys, status constraints and one active connection per owner/provider.
- Why: Enforce identity and connection ownership in PostgreSQL before exposing
  customer endpoints. Retain revoked/error records for later delivery history.
- How to check: `docker compose run --rm dev`; tests use isolated, temporary schemas
  to exercise duplicate hashes, duplicate active connections and invalid owners/statuses.

### feat: model analyses and deliveries with ownership constraints
- What: Added analysis/report storage and delivery history with separate statuses,
  composite foreign keys, fixed recipients and evidence required for sent deliveries.
- Why: A delivery cannot reference another owner's analysis/connection or change
  the analysis recipient, even if an application query is later implemented incorrectly.
- How to check: `docker compose run --rm dev`; 34 tests pass, including cross-owner
  links, recipient overrides, invalid status, missing sent evidence and independent states.

### feat: configure Alembic for async PostgreSQL migrations
- What: Added the Alembic config, async environment and revision template.
- Why: Read credentials through Settings, avoid putting a DSN in the ini file,
  and support an existing transaction for isolated migration tests.
- How to check: Run `alembic current` against PostgreSQL and
  `alembic upgrade head --sql` inside dev with DB settings supplied. Both pass;
  no schema revision has been added in this scaffold commit.

### feat: migrate the customer analysis and delivery schema
- What: Added revision `0001` and an upgrade/downgrade/model-parity test.
  Model constraint tests now create their tables through Alembic, not create_all.
- Why: Test the same schema a clean installation receives. Composite ownership
  constraints and indexes must survive both migration directions.
- How to check: `docker compose run --rm dev`; 35 tests pass. The migration test
  upgrades, compares model metadata, downgrades, upgrades again and runs Alembic check.

### feat: generate and verify peppered customer API keys
- What: Added random 256-bit API keys with a public UUID locator, HMAC-SHA256
  digests and constant-time comparison. Settings validates the secret pepper length.
- Why: Store only a digest; the UUID alone never authenticates a caller. HMAC is
  the standard keyed SHA-256 construction, avoiding custom pepper concatenation.
- How to check: `docker compose run --rm dev`; 42 tests pass, including wrong
  suffix, changed owner, changed pepper, malformed keys and secret-safe settings.

### feat: authenticate customers and expose their own identity
- What: Added the bearer-key dependency and `GET /me`, returning only id, name
  and created_at. Missing/malformed/unknown/wrong keys consistently return 401.
- Why: Resolve the customer exclusively from a verified key. Request body/query
  customer IDs cannot select another identity; hashes and credentials never appear.
- How to check: `docker compose run --rm dev`; A/B endpoint tests cover attempted
  identity overrides, all invalid-key cases and fail-closed behavior without a pepper.

### fix: use defaults for optional blank environment values
- What: Enabled empty-value handling in Settings and extended the dotenv test.
- Why: The names-only template contains blank optional LLM fields. Copying it
  must not prevent migration/seed commands from starting before inference is configured.
- How to check: `docker compose run --rm dev`; all 49 tests pass. Invalid nonempty
  providers, ports and short peppers are still rejected; a missing pepper cannot authenticate.

### feat: seed two demo customers without reissuing their keys
- What: Added the Docker-runnable seed command and tests for stored hashes,
  repeat runs, concurrent runs and missing pepper configuration.
- Why: Print each new key only after its transaction commits. Stable demo IDs
  and a transaction lock prevent duplicate customers or silent key rotation.
- How to check: `docker compose run --rm dev`; seeding tests pass. After migrations,
  run `python -m scripts.seed_customers` inside api; save first-run keys privately.
  A second run returns existing customers without keys. Never record the first output.

### feat: run migrations and customer seeding from the Docker runtime
- What: Included Alembic/scripts in the non-root runtime image and passed DB/pepper
  settings explicitly to API/dev containers. Added the new empty pepper variable.
- Why: No host Python is required. n8n does not receive the API-key pepper.
  Keep dotenv tests independent of the container's configured pepper.
- How to check: `docker compose run --rm api alembic upgrade head`, then start the
  stack and seed. Runtime A/B checks passed without printing keys; rerun did not
  rotate keys. API UID is 10001; migration is 0001; all 52 tests pass.

### ci: include migration code in type checking
- What: Added `migrations` to CI's mypy command.
- Why: Migration code now ships in the runtime and needs the same static checks
  as application and maintenance scripts.
- How to check: `docker compose run --rm dev mypy app scripts migrations` passes;
  pytest includes migration round-trip and schema parity checks.

### docs: explain customer setup authentication and data ownership
- What: Updated README, request examples and design decisions for M1, including
  migration/seed commands, private key handling, `/me` and remaining milestone boundaries.
- Why: Make the full Docker setup and one-time seed behavior reviewable without
  exposing keys or implying that analysis/email endpoints already exist.
- How to check: Follow the M1 setup and A/B identity requests in README. Local
  runtime verification passed; all 52 tests pass with 96.17% app coverage.

### chore: add HTTP dispatch and email validation dependencies
- What: Moved httpx into runtime dependencies and added email-validator and respx.
- Why: Validate recipients without DNS checks and test n8n HTTP calls without live
  external services. Keep the lockfile consistent with each buildable commit.
- How to check: Build api/dev and run the existing Docker suite, Ruff and mypy.

### feat: validate competitive analysis requests
- What: Added bounded company/competitor inputs, exactly two competitors, email
  validation, priorities and public HTTP URL checks. Unknown identity fields are ignored.
- Why: Keep ownership separate from caller data and send only validated research
  fields. URL syntax checks do not replace M3 DNS/redirect checks at fetch time.
- How to check: `docker compose run --rm dev`; 70 tests pass, including description-only
  input, invalid email/priorities/counts and credentialed/private URLs.

### feat: enforce atomic analysis status transitions
- What: Added the explicit state graph, safe failure messages and owner-scoped
  compare-and-update transitions with server timestamps.
- Why: Only one worker can claim a queued row. Terminal results cannot be
  overwritten by a late callback, dispatch error or timeout.
- How to check: `docker compose run --rm dev`; 77 tests pass, including competing
  claims, wrong-owner updates, illegal transitions and preservation of completed reports.

### feat: dispatch research inputs to n8n with bounded retries
- What: Added validated service settings and an httpx client with a total attempt
  deadline, header authentication and an explicit research-only payload.
- Why: Recipients/customer credentials never reach n8n. Retry only connection
  failures and 429s; ambiguous read/write/5xx failures could already have started work.
- How to check: `docker compose run --rm dev`; 92 tests pass. respx verifies payloads,
  recovery, retry exhaustion, rejection, redirects, timeout and missing configuration.

### test: share authenticated API and workflow fixtures
- What: Moved the existing isolated database, customer and workflow fixtures into conftest.
- Why: Reuse the same real PostgreSQL setup across API, job and callback tests.
- How to check: `docker compose run --rm dev`; existing tests retain their assertions.

### feat: dispatch queued analyses after committing their running state
- What: Added the background job, atomic claim and safe dispatch failure recording.
- Why: An immediate callback sees a committed running row; duplicate dispatch and
  late HTTP errors cannot overwrite a finished report. Storage failures are logged safely.
- How to check: `docker compose run --rm dev`; 97 tests pass, including concurrent
  workers, fast callbacks, unreachable n8n and redacted storage errors.

### feat: expose owner-scoped analysis creation status and reports
- What: Added POST/GET analysis endpoints, three report formats, latest delivery
  status and validation responses that omit rejected input values.
- Why: Persist the fixed recipient separately and derive ownership only from auth.
  Hide other owners with 404 and keep incomplete reports unavailable.
- How to check: `docker compose run --rm dev python -m pytest tests/test_analyses.py
  --no-cov`; six endpoint tests pass with fake n8n. Ruff and mypy pass.

### feat: define the signed n8n callback transport contract
- What: Added bounded success/failure envelopes, source metadata and raw-body
  HMAC-SHA256 helpers. Failures accept known codes, never arbitrary upstream text.
- Why: Bind callback identity inside the signature and reject malformed transport.
  Full report structure and evidence validation remain explicitly scoped to M3.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_callback_schemas.py --no-cov`; eight tests pass, plus Ruff and mypy.

### feat: accept signed callbacks with atomic terminal updates
- What: Added HMAC-authenticated callbacks, signed ID binding, bounded body reads,
  strict result parsing, safe HTML and duplicate logging.
- Why: A valid callback for one analysis cannot be replayed onto another. Concurrent
  callbacks and late failures preserve the first terminal result; email stays separate.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_callbacks.py --no-cov`; 14 tests pass, plus the eight schema tests.

### feat: expire abandoned analysis work with a bounded reaper
- What: Added configured running/queued deadlines, bounded batches and row locks
  that let multiple reapers safely skip work already held by another transaction.
- Why: Missing callbacks become n8n_timeout; lost in-process dispatch becomes
  dispatch_timeout. Completed reports are never retried or overwritten.
- How to check: `docker compose run --rm dev python -m pytest tests/test_reaper.py
  --no-cov`; four tests pass for deadlines, concurrent workers, locks and storage errors.

### feat: manage the timeout reaper with API startup and shutdown
- What: Start the reaper when enabled and cancel/await it before disposing the engine.
- Why: Keep recovery running with the API while letting isolated tests disable it.
- How to check: `docker compose run --rm dev`; 130 tests pass with 90.40% coverage,
  including explicit startup/shutdown cancellation. Ruff and mypy pass.

### test: keep latest delivery status separate from analysis results
- What: Added an endpoint test with multiple delivery attempts and a completed report.
- Why: A failed latest delivery must remain visible without changing analysis completion.
- How to check: `docker compose run --rm dev python -m pytest tests/test_analyses.py
  --no-cov`; all seven endpoint tests pass, with Ruff and mypy clean.

### feat: wire workflow secrets and timeout settings through Compose
- What: Passed separate webhook/callback secrets to API/n8n, exposed bounded
  dispatch/deadline settings, and enabled the API reaper while keeping dev isolated.
- Why: Run the complete M2 path in Docker without sharing customer credentials
  or requiring live LLM/Google access.
- How to check: `docker compose config --quiet`; build api/dev, migrate, and start
  the stack. Disposable runtime checks passed for missing-workflow failure, signed
  fixtures, A/B isolation, all report formats, duplicates and live timeout recovery.

### docs: explain the analysis lifecycle and signed workflow contract
- What: Updated setup/request examples and documented callback payloads, HMAC,
  retries, timeout recovery, safe HTML and the remaining M3/M4 boundaries.
- Why: Make M2 reviewable without suggesting that transport fixtures perform
  real research or email. State the limits of in-process background dispatch.
- How to check: Follow README and requests.http; full Docker verification passes
  with 131 tests and 90.40% app coverage. Runtime A/B and timeout checks pass.

### fix: remove the callback typing suppression rejected by clean CI
- What: Removed a type-ignore accepted by the local incremental cache but rejected
  as unused by clean CI. README now uses an uncached mypy command.
- Why: The typed Pydantic adapter already checks correctly without a suppression.
- How to check: `docker compose run --rm dev mypy --no-incremental app scripts
  migrations`; rerun the 22 callback/schema tests and inspect the updated PR checks.

### feat: define the structured competitive report schema
- What: Added bounded profiles, comparison cells, insights, SWOT, recommendations
  and sources, plus reusable synthetic report fixtures.
- Why: Require three companies and all eight dimensions while preserving explicit
  unavailable values and the distinction between facts and interpretation.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_report_schemas.py --no-cov`; nine tests, Ruff and uncached mypy pass.

### feat: validate report claims against collected evidence
- What: Bound profiles to the requested companies, removed unsupported facts,
  converted unsupported factual cells to unavailable and flagged omissions.
- Why: Model-generated source metadata cannot authenticate a claim. Source titles
  and timestamps come from collected pages with nonempty text; interpretations stay labeled.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_report_evidence.py --no-cov`; seven tests, Ruff and mypy pass.

### feat: render consistent Markdown and HTML from validated reports
- What: Added readable report sections, comparison tables, numbered source links,
  fact/interpretation labels and escaped model text in both output formats.
- Why: Generate saved formats from one accepted JSON report. Never trust model HTML
  or let model text inject active markup into report pages or future email bodies.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_report_renderer.py --no-cov`; three rendering/security tests pass.

### feat: validate and render reports before completing callbacks
- What: Connected report/evidence checks and backend rendering to signed callbacks.
  Invalid report structure or mismatched companies now fails with invalid_report.
- Why: Never complete an analysis with malformed report data or trust independently
  supplied Markdown. Existing transport Markdown is accepted only for compatibility.
- How to check: `docker compose run --rm dev`; 153 tests pass with 92.53% coverage.
  Ruff and uncached mypy pass; callback tests cover malformed reports and removed claims.

### feat: authenticate and validate reusable workflow inputs
- What: Added tested n8n Code-node helpers for constant-time header authentication,
  bounded input validation, fixed callback destinations and research-domain planning.
- Why: One workflow accepts every customer's research inputs without carrying
  recipients, API keys or caller identity into later nodes.
- How to check: Run `node --test tests/n8n/input.test.cjs` in the pinned n8n Docker
  image; four tests pass. The workflow helpers require no inference credentials.

### feat: plan polite research from robots rules
- What: Added agent-group selection, Allow/Disallow precedence, wildcard/end rules,
  path normalization, crawl-delay handling and bounded official-site page planning.
- Why: Skip unavailable/blocked robots responses and sites whose requested delay
  exceeds the run budget. Missing robots (404/410) permits the small fixed path set.
- How to check: Run `node --test tests/n8n/robots.test.cjs` in the pinned n8n
  Docker image; five tests pass, including restrictive and malformed responses.

### feat: collect bounded public evidence for each company
- What: Added HTTP-result filtering, HTML input caps, deduplicated source metadata,
  per-page excerpts and independent text budgets for all three companies.
- Why: Blocked/redirected/error pages are not evidence. Large first-company pages
  cannot consume the competitors' entire prompt budget; collection limits stay visible.
- How to check: Run `node --test tests/n8n/evidence.test.cjs` in the pinned n8n
  Docker image; three tests pass for filtering, caps, empty pages and deduplication.

### feat: export the backend report schema for workflow validation
- What: Added a Docker-runnable schema exporter, the generated JSON contract and
  a drift test comparing it to the Pydantic report model.
- Why: n8n prompts and validation share the backend's field names and constraints
  without maintaining an independent handwritten report schema.
- How to check: `docker compose run --rm dev python -m scripts.export_report_schema
  --check`; the schema drift test and Ruff checks pass.

### feat: add configurable Gemini and Anthropic inference adapters
- What: Added provider-specific HTTP bodies, a shared evidence-only prompt, native
  JSON grammars, response normalization and eligibility for one output-repair attempt.
- Why: Provider/model remain explicit environment choices. Quota, refusal and
  truncation failures do not trigger retries or a paid-provider fallback.
- How to check: Run `node --test tests/n8n/inference.test.cjs` in the pinned n8n
  Docker image; six mocked provider tests pass without external inference calls.

### feat: sign workflow callbacks without exposing provider errors
- What: Added exact-byte HMAC callback construction for completed reports and safe
  failure codes, with the analysis identity inside the signed body.
- Why: Send no shared key or raw provider error in workflow output; backend
  idempotency makes repeated delivery of the same signed result safe.
- How to check: Run `node --test tests/n8n/callback.test.cjs` in the pinned n8n
  Docker image; Unicode signing, secret absence and sanitized failure tests pass.

### feat: assemble the reusable research workflow from tested node sources
- What: Added the workflow assembler and graph checks for authentication, robots,
  native HTTP/HTML nodes, evidence, provider branches, one repair and signed callbacks.
- Why: Keep logic reviewable outside a large export while using real n8n nodes
  for research and inference. The graph has no loop that can repeat paid work.
- How to check: `docker compose run --rm dev python -m pytest tests/test_workflow.py
  --no-cov`; graph/secret checks and uncached mypy pass. The pinned n8n CLI imports it.

### fix: preserve report fields while simplifying provider schemas
- What: Kept property and definition names intact when removing schema metadata
  and unsupported bounds from provider grammars.
- Why: A report's real source field named title must survive removal of schema
  annotation titles. Otherwise required fields could contradict additionalProperties.
- How to check: The six Docker Node inference tests pass, including the exported
  ReportSource title field. Backend validation retains the full original constraints.

### fix: reject report text that PostgreSQL cannot store
- What: Added UTF-8/null-character validation to report prose and collected source text.
- Why: Malformed model text must fail validation cleanly rather than produce a
  database error after an otherwise valid signed callback.
- How to check: Docker schema/callback/export tests pass (29 cases), including
  null characters and unpaired Unicode surrogates; schema generation remains unchanged.

### feat: add the importable competitive analysis workflow
- What: Added the generated single-workflow JSON and a test parsing every embedded
  Code node in the pinned n8n JavaScript runtime.
- Why: Provide a concrete import artifact while retaining small, tested source files
  for review. It uses environment references and contains no saved execution data.
- How to check: Build/check with `python -m scripts.build_workflow` in dev, scan with
  `check_n8n_export.py --require-export`, then import into n8n. Offline engine runs
  have completed A/B reports, one repair and a quota failure. User UI round-trip is pending.

### fix: validate incoming company text before JSONB storage
- What: Applied the shared UTF-8/null-character check to company names and descriptions.
- Why: Reject unstoreable request text with 422 before creating an analysis.
- How to check: `docker compose run --rm dev python -m pytest
  tests/test_analysis_input.py --no-cov`; all 20 input validation tests pass.

### feat: constrain research networking and workflow data retention
- What: Enabled n8n DNS/IP SSRF protection, allowed only the API callback hostname,
  exposed crypto/url helpers, disabled saved execution data and limited concurrency.
- Why: Research must not reach private hosts or retain credentials/customer inputs
  in execution history. The bundled workflow uses fixed public-provider URLs.
- How to check: The real Docker n8n smoke run blocks private DNS and redirects,
  respects robots rules, completes reports, and sends signed callbacks to the API.

### test: prepare isolated workflow fixtures without live credentials
- What: Added a Docker command that creates an ignored offline workflow copy and
  random disposable environment, plus an explicit scripts package for typing.
- Why: Repeatable engine checks must never use live inference or overwrite the
  user's environment. Only test provider URLs and synthetic-data retention differ.
- How to check: Run `python -m scripts.prepare_workflow_test` in the dev image.
  It creates `.tmp/workflow-test.env` without printing or replacing existing secrets;
  uncached mypy passes across 30 application, script and migration files.

### test: exercise research and provider branches through the real n8n engine
- What: Added an isolated Docker overlay, local pages/provider fixtures and an
  API-driven smoke check for completed reports, failures and customer isolation.
- Why: Helper mocks cannot establish native node behavior, DNS blocking, HTML
  extraction, webhook registration or signed callback wiring in the pinned engine.
- How to check: Follow the offline commands in `docs/n8n.md`. Eight Gemini scenarios
  and the Anthropic branch pass without live inference; all three report formats
  are readable only by their owner and delivery stays not_requested.

### ci: require the workflow export and run both offline inference adapters
- What: Added schema/export drift checks, pinned Node tests and the isolated n8n
  engine smoke run to CI. The export checker now distinguishes workflows from schemas.
- Why: A report schema alone must not satisfy the required workflow artifact, and
  each pushed revision should exercise actual node wiring without paid credentials.
- How to check: Docker checks pass: 162 Python tests, 92.45% app coverage, 21 Node
  tests, uncached mypy, export/schema checks, and the clean-volume engine smoke run.

### docs: update local setup and requests for research reports
- What: Updated the README, empty environment template and HTTP examples for M3.
- Why: Users need the published workflow, canonical company URLs and private model
  configuration before live analysis; offline checks and pending UI work stay explicit.
- How to check: Follow the Docker setup and workflow links. All environment values
  remain blank, and requests contain reserved example domains rather than credentials.

### docs: explain workflow setup, evidence limits and the UI checkpoint
- What: Added the n8n import/provider guide, reproducible offline engine commands,
  report callback contract and rendering/research design decisions.
- Why: Keep live versus offline evidence clear and document coverage/security
  limits. The original build prompt requires user UI review/export before completion.
- How to check: Clean Docker volumes pass the documented migrations, import and
  eight-scenario Gemini smoke check; the Anthropic branch also passes. Follow the
  numbered UI checklist next; no real provider call or Gmail delivery is claimed.

### fix: match researched websites without URL fragments
- What: Ignore fragments when matching report profile URLs to stored research inputs.
- Why: n8n removes fragments before HTTP research. A request such as `/#pricing`
  must still match its resulting page; changed paths, queries and hosts must fail.
- How to check: All 11 Docker evidence tests pass, including fragments for all three
  profiles, description-only customers and path/query mismatches. Ruff and uncached
  mypy pass; CI reruns the complete suite and offline engine on this revision.

### fix: preserve execution deadlines when n8n UI imports omit settings
- What: Added the 600-second Compose execution default and completed the UI
  verification notes and import/export checklist.
- Why: The user's saved 37-node workflow matched the tested code and connections,
  but UI import omitted its timeout and retention settings. The downloaded file
  was a separate empty workflow, so the saved workflow was retrieved directly.
- How to check: The saved export passes the credential scan. Restore reviewed
  parameter defaults/settings, preserve UI layout/IDs, publish and export again;
  compare nodes/connections/settings and verify the production webhook rejects an
  unsigned request. CI exercises both provider adapters with offline fixtures.

### chore: add the Fernet encryption dependency for Gmail tokens
- What: Added cryptography and locked version 51.0.1 with its runtime dependencies.
- Why: Use maintained authenticated encryption for per-customer refresh tokens
  and short-lived OAuth PKCE verifiers instead of implementing encryption ourselves.
- How to check: Docker development/runtime images build with the locked dependency;
  the existing 166 PostgreSQL-backed tests pass with 92.46% app coverage.

### feat: encrypt Gmail credentials with customer and purpose binding
- What: Added Fernet token protection and redacted Gmail/OAuth settings, including
  redirect validation and a separate state-signing secret.
- Why: A credential copied between customers or between refresh-token and PKCE
  storage must fail decryption validation. Configuration remains optional until setup.
- How to check: Fifteen Docker configuration/encryption tests pass, including
  wrong keys, damaged ciphertext, customer/purpose swaps and unsafe redirect URLs.
  Ruff and uncached mypy pass.

### feat: persist OAuth attempts and delivery lifecycle timestamps
- What: Added encrypted PKCE attempt storage, Google account identity, delivery
  timestamps and a unique index preventing concurrent sends for one analysis.
- Why: Consent must be single use, and delivery claims need database enforcement.
- How to check: Twelve Docker migration/model tests pass, including downgrade,
  re-upgrade and ORM/schema parity. Ruff and uncached mypy pass.

### feat: sign expiring Gmail OAuth state and generate PKCE challenges
- What: Added customer-bound HMAC state with a ten-minute lifetime and PKCE S256.
- Why: Callback identity must come from verified state, and exchanged codes must
  match the verifier retained by this backend.
- How to check: Eight Docker tests cover signature changes, malformed input,
  expiry boundaries, future issuance and PKCE. Ruff and uncached mypy pass.

### feat: add the Google OAuth and Gmail HTTP adapter
- What: Added optional Gmail configuration, consent URL construction, token
  exchange/refresh, verified identity lookup and a single-attempt Gmail send.
- Why: Keep credentials in the backend and expose safe errors. An ambiguous send
  cannot be retried automatically without risking duplicate email.
- How to check: Nineteen mocked Google tests pass in Docker: PKCE forms, offline
  scope requirements, identity, message IDs, revoked tokens, throttling and timeouts.
  Ruff and uncached mypy pass; no live Google calls were made.

### feat: connect and disconnect each customer's Gmail account
- What: Added private consent/start/callback and owner-scoped connection endpoints.
  Callback state is consumed before Google calls; reconnect clears the old credential.
- Why: Resolve the customer from authenticated start and signed state, keep refresh
  tokens encrypted, and expose only safe connection metadata.
- How to check: Eleven Docker API tests pass: PKCE, encrypted storage, concurrent
  replay, expired/replaced links, missing consent, reconnect and A/B isolation.
  Ruff and uncached mypy pass. Google endpoints are mocked.

### feat: build Gmail MIME messages from the saved report
- What: Added plain-text/HTML MIME construction with fixed sender and recipient,
  a correlation Message-ID, and a normalized subject.
- Why: Preserve the readable report while rejecting invalid addresses and header
  injection. Message-ID is not treated as a provider deduplication guarantee.
- How to check: Four Docker tests decode MIME, verify Unicode/body/address handling
  and reject invalid or equal sender/recipient addresses. Ruff and mypy pass.

### feat: claim deliveries with an explicit atomic status machine
- What: Added owner-scoped queued/sending/sent/failed transitions and lifecycle times.
- Why: Only one worker can claim a queued delivery. A sent record requires provider
  evidence, and terminal outcomes cannot be silently retried or overwritten.
- How to check: Nine Docker tests cover concurrent claims, cross-owner rejection,
  immutable terminal outcomes, invalid transitions and required message IDs/errors.
  Ruff and uncached mypy pass.

### feat: send reports with the owner's verified Gmail credential
- What: Added a worker that claims once, decrypts the saved connection, refreshes
  access, verifies Google identity, sends MIME and records provider evidence.
- Why: Never select another customer's connection or retry an uncertain send.
  Revoked credentials fail delivery while leaving the completed analysis intact;
  stale failures cannot erase a newly rotated credential.
- How to check: Eleven Docker worker tests pass, including concurrent execution,
  invalid_grant, mismatched identity, encryption, token rotation and send errors.
  The full 255-test suite passes with 89.14% coverage; Ruff and mypy pass.

### feat: expose owner-scoped report delivery requests and history
- What: Added delivery POST/GET with fixed recipient/connection selection, safe
  status responses and guards against simultaneous, successful or uncertain resends.
- Why: The caller may send only their completed report using their own active Gmail
  account. An explicit retry is allowed only after a definite failure.
- How to check: Ten Docker API tests pass with distinct A/B refresh tokens, senders,
  recipients and message IDs, plus override rejection, 404 isolation and concurrent
  POSTs. All 255 application tests and uncached typing checks pass.

### feat: expire abandoned deliveries and OAuth attempts
- What: Extended the background reaper with bounded delivery and consent cleanup.
  Queued timeouts are definitely unsent; sending timeouts have an unknown outcome.
- Why: Process interruptions must not leave permanent in-progress statuses or trigger
  automatic email retries. Cleanup failures are logged without database details.
- How to check: Seven new Docker reaper cases and the existing reaper tests pass,
  covering deadlines, terminal records, expired PKCE and cancellation after errors.
  The full suite passes with 89.14% coverage; Ruff and mypy pass.

### chore: pass Gmail settings only to the API and suppress callback access logs
- What: Added optional blank Gmail variables to the template and API environment,
  and disabled runtime Uvicorn access logs.
- Why: OAuth code/state appear in callback URLs. Gmail secrets must stay out of
  access logs and the n8n environment; research works before Gmail is configured.
- How to check: The isolated Docker API builds, migrates to 0002 and starts healthy.
  Health requests produce no URL access logs. All 255 tests pass with blank Google
  environment settings; the user's running stack and environment were not changed.

### chore: prepare local Gmail protection keys without displaying them
- What: Added a Docker-run setup helper that fills only missing/blank Fernet and
  state-signing keys in the ignored .env file, using an atomic replacement.
- Why: Users should not copy secret output from a terminal or accidentally rotate
  keys while completing Google setup. Existing secrets and unrelated settings stay intact.
- How to check: Two Docker tests verify valid independent keys, repeat-run preservation,
  no printed secrets, duplicate-assignment rejection and no temporary leftovers.
  Ruff and uncached mypy pass.

### docs: explain Google setup and per-customer Gmail delivery
- What: Added the Google Cloud checklist, private Docker setup, A/B consent/send
  steps, retry limits, local disconnect semantics and encryption-key rotation note.
  Updated the README and HTTP examples for M4.
- Why: The remaining live consent and Sent/inbox checks require the user's accounts.
  Mocked tests and provider message IDs must not be presented as inbox evidence.
- How to check: Review docs/gmail.md and requests.http. Docker runtime/migrations,
  255 application tests, two setup-helper tests, 21 Node tests, uncached types and
  export/schema drift checks pass. Git history and staged configuration scan clean.

### ci: retry transient n8n image downloads before running tests
- What: Added an explicit three-attempt image pull with short backoff and a five-minute
  step limit. The JavaScript test command uses the downloaded image with pull disabled.
- Why: Main CI run 50259334553 failed before tests because Docker Hub reset the anonymous
  token request. The release checks on the same commit passed. Retry only image download;
  do not hide application or test failures with whole-job retries.
- How to check: Docker actionlint passes. A simulated Docker command verifies immediate
  success, recovery on attempt three and nonzero exit after three failures. All 21 Node
  tests pass. The original failed main job was rerun; PR CI verifies the updated workflow.

### feat: generalize encrypted connections for Gmail and Brevo
- What: Added migration 0003 with provider-neutral credential/identity columns,
  Gmail compatibility aliases and one active connection per customer across providers.
- Why: Delivery must use one deliberately selected owner connection. Provider changes
  must preserve existing Gmail ciphertext and must not silently discard Brevo records.
- How to check: Migration/model and existing Gmail connection/worker tests pass in Docker.
  The data-preservation test checks upgrade/downgrade and rejects a lossy downgrade.
  Ruff and uncached mypy pass.

### feat: share safe email errors and bind credentials to their provider
- What: Added a shared email error contract and a separate Brevo API-key encryption
  purpose. Existing Gmail error imports remain compatible.
- Why: Copying encrypted credentials between customers or providers must fail, and
  provider error bodies must not expose credentials or private upstream details.
- How to check: Seven encryption tests and nineteen Google-client tests pass in Docker;
  Ruff and uncached mypy pass. Both Gmail and Brevo ciphertext reject cross-provider use.

### refactor: send email through a provider interface
- What: Added a provider protocol, a Gmail adapter and provider selection; the delivery
  worker now handles ownership, encryption and lifecycle independently of Gmail HTTP calls.
- Why: Add providers without duplicating tenant isolation, retry guards or state handling.
  Google identity verification and refresh-token rotation remain inside the Gmail adapter.
- How to check: All twenty-one existing delivery worker/API tests pass in Docker through
  the shared interface, including distinct A/B credentials, concurrency and revoked tokens.
  Ruff and uncached typing checks pass.

### feat: add the Brevo sender verification and delivery adapter
- What: Added fixed-endpoint Brevo API calls, verified sender lookup and message-ID
  handling behind the shared provider interface. Brevo works without Google settings.
- Why: Each customer supplies their own credential and selects a sender it can access.
  Account restrictions, quotas and uncertain sends must fail safely without fallback.
- How to check: Eighteen mocked Brevo tests pass for identity, API-key headers,
  message content, invalid keys, credits, rate limits, redirects and timeouts.
  Full Docker suite: 296 tests, 89.77% coverage; Ruff and uncached mypy pass.

### feat: connect customer-owned Brevo senders through the API
- What: Added authenticated Brevo connection creation, encrypted API-key storage,
  provider-neutral connection metadata and delivery configuration selection.
- Why: Switching providers replaces only the caller's active connection and unused
  consent links. Failed setup leaves the current connection intact.
- How to check: Ten new API cases cover A/B keys and senders, mixed Gmail/Brevo use,
  switching, disconnect, secret-safe validation and failure without provider fallback.
  All 296 Docker tests pass with 89.77% coverage; runtime migration 0003 is healthy.

### feat: connect Brevo from a private Docker setup file
- What: Added a setup CLI that reads customer/API credentials from an ignored local
  environment file, connects through the backend and prints only public metadata.
- Why: Keep keys out of command arguments, logs and exported request collections.
  Reject insecure remote API URLs and do not echo provider error responses.
- How to check: Eight Docker setup tests pass for redaction, failures and URL validation.
  The full 296-test suite, Ruff, uncached mypy and runtime image build pass.

### docs: provide Gmail and Brevo setup paths for test accounts
- What: Added Brevo signup/sender/API-key instructions, private A/B connection files,
  Docker update commands and delivery verification steps. Updated README/Gmail links.
- Why: The user requested provider choice and test accounts without personal inboxes.
  Custom domains remain optional; free-address rewriting and temporary inbox limits
  are disclosed. A shared test account is not claimed as provider-account isolation.
- How to check: Follow docs/brevo.md. All 296 Docker tests pass; live Brevo setup and
  inbox verification remain user steps. The API was built and migrated in isolation.

### docs: record the provider-agnostic email agreement and requests
- What: Updated the working agreement, architecture decisions and HTTP examples for
  the user's Gmail/Brevo requirement and explicit one-connection provider selection.
- Why: Keep future contributors and manual tests aligned with the accepted scope,
  credential boundaries, fixed recipients and no-fallback behavior.
- How to check: Review the placeholder-only Brevo requests and design notes.
  Existing Docker quality checks pass; final secret/pre-commit checks run before push.

## M5 — Reliability and isolation

### feat: add secret-safe structured logging
- What: Added JSON event formatting, recursive credential-field redaction and a strict
  allowlist of diagnostic fields. Raw messages, exception text and request bodies are omitted.
- Why: Correlate failures without exposing customer inputs, OAuth codes or provider keys.
- How to check: Eleven focused Docker tests cover nested sensitive fields, exceptions,
  arbitrary messages and invalid context. Ruff and uncached mypy pass.

### feat: define a consistent safe API error contract
- What: Added shared HTTP, validation and unexpected-error handlers returning only
  error_code and message. Existing authentication headers and no-store caching are preserved.
- Why: Clients need one error format, without rejected inputs or upstream error text.
- How to check: Twelve Docker error-handler cases cover status codes, malformed inputs,
  unknown routes and safe email errors. Ruff and uncached mypy pass.

### refactor: apply the public error contract across API routes
- What: Installed shared handlers and updated authentication, Gmail, Brevo and delivery
  assertions for top-level error_code/message responses.
- Why: Remove the previous mix of detail strings, validation lists and nested error objects.
- How to check: Docker authentication, connection, delivery, callback and error-handler
  suites pass. Existing HTTP status codes and ownership checks are preserved.

### feat: correlate requests and background tasks without logging inputs
- What: Added generated X-Request-ID headers and context, safe JSON request events,
  generic unexpected-error responses, and runtime logging setup.
- Why: Trace API and background failures without trusting supplied request IDs or logging
  OAuth queries, unknown paths, credentials, request bodies or exception details.
- How to check: Docker tests verify twelve concurrent requests retain distinct IDs through
  background work, and unexpected failures/unknown routes expose no private input.

### feat: log committed analysis lifecycle events
- What: Added analysis creation, n8n acknowledgement, dispatch failure and applied-callback
  events with analysis IDs and safe error codes.
- Why: Follow an analysis across separate request IDs without logging research inputs or reports.
- How to check: Docker analysis, dispatch and callback suites pass. Events are emitted after
  successful database commits and rejected/duplicate transitions preserve existing results.

### feat: trace delivery outcomes and timeout recovery
- What: Added delivery creation/sending/sent/failed and committed timeout events, including
  analysis/delivery IDs and safe failure codes without recipient or credential values.
- Why: Diagnose interrupted work while preserving the no-resend rule for uncertain delivery.
- How to check: Docker delivery worker and reaper suites cover revoked access, ambiguous
  sends and stale jobs. All state changes still use atomic owner-scoped transitions.

### test: exercise the complete two-customer report and delivery flow
- What: Added an API/database flow from authenticated analysis creation through signed
  callbacks, private report formats, Brevo delivery and disconnect. Added an authentication
  matrix covering every customer endpoint.
- Why: Prove the pieces work together and prevent foreign-resource access, recipient
  overrides, duplicate sends and credential/report leakage into logs or n8n dispatches.
- How to check: Three new Docker integration cases pass with real PostgreSQL and mocked
  provider HTTP. Existing Gmail and mixed-provider suites cover the other email adapter.

### docs: align generated API schemas with the error contract
- What: Registered the shared ApiError response model before routes are included.
- Why: Swagger and generated clients must describe the same error_code/message fields
  actually returned by validation and HTTP error handlers.
- How to check: Docker OpenAPI tests verify the 422 response references ApiError and its
  two required fields. Error-handler cases, Ruff and uncached mypy pass.

### fix: explain SMTP keys during Brevo API setup
- What: Reject known Brevo SMTP-key inputs locally with the correct dashboard location;
  documented standard API keys and added coverage for the new top-level error response.
- Why: The live setup exposed an understandable SMTP/API-key mix-up. Explain the fix
  without a provider round trip or printing the credential.
- How to check: Ten Docker setup tests pass, including zero network calls for an SMTP
  key and safe handling of top-level API errors. Ruff passes.

### docs: explain diagnostics and reproducible failure recovery
- What: Added a reliability guide with the error contract, request/log correlation,
  isolated tests, manual failure cases, recovery steps and remaining production gaps.
- Why: Reviewers need reproducible evidence and clear limits around in-process jobs,
  uncertain sends and local credential files.
- How to check: Follow docs/reliability.md. The isolated Docker runtime passes auth,
  validation, unknown-route and provider-configuration checks; its captured JSON logs
  correlate each probe and omit synthetic keys, input values and OAuth query data.
  Final local suite: 327 tests pass with 89.22% application coverage. Lint, formatting,
  uncached typing, repository hooks, runtime build/migration and secret-history scans pass.

## M6 — Documentation and demo

### build: include curl in the Docker demo tools
- What: Added curl to the development image; the runtime image is unchanged.
- Why: Run the requested curl-based walkthrough without host Python, Node or curl setup.
- How to check: Build the development target and run curl --version inside Docker.

### feat: add a private curl client for the demo
- What: Added a bounded curl client that reads application keys from private files,
  supplies authorization on stdin, and displays only approved API error codes.
- Why: Demonstrate real HTTP calls without placing credentials in shell arguments
  or leaking provider responses into a recording.
- How to check: Docker pytest tests/test_demo_http.py --no-cov passes seven cases,
  including a real curl request to a local HTTP server; Ruff and mypy pass.

### feat: add a resumable customer demo
- What: Added the Docker shell entry point and runner for one customer or A/B,
  report downloads, reciprocal isolation checks, and explicit email delivery.
  Private state records request intent before writes and retains analysis IDs.
- Why: Review reports before sending and resume interrupted polling without
  automatically repeating inference or an uncertain email request.
- How to check: Nine Docker runner tests pass for A/B ownership, saved formats,
  repeat resumes, lost responses, failed analysis/delivery and unsafe run paths.
  Ruff, mypy, shell syntax and the Docker --help command pass.

### docs: add the complete Docker demo walkthrough
- What: Added distinct A/B input templates, private setup, resumable report and
  explicit delivery commands, equivalent curl calls and a recording checklist.
- Why: A reviewer can repeat the demonstration with one sender first, then both
  customers, and distinguish provider acceptance from verified inbox delivery.
- How to check: Validate the example inputs with AnalysisInput; run the documented
  Docker --help command and report/resume checks. Templates contain no real inboxes.

### docs: explain implementation decisions and production limits
- What: Added the concise implementation note covering research, provider adapters,
  ownership, credentials, sender/recipient binding, persistence and failure handling.
- Why: Make the architectural choices and evidence limits reviewable in one place.
- How to check: Compare the note with the API/workflow contracts and isolation tests;
  verify that live delivery and stronger production guarantees are not claimed.

### fix: allow public IPv4 research through the n8n guard
- What: Removed the blanket IPv4-mapped IPv6 range from the extra SSRF block list.
  Added regression checks against the installed n8n guard and Compose configuration.
- Why: Live research exposed that Node's BlockList applies that range to ordinary
  IPv4 too, blocking every public IPv4 site. Private mapped addresses are already
  covered by the default IPv4 rules; the broad additional range was incorrect.
- How to check: Run the pinned n8n Node tests. Public IPv4/IPv6/mapped addresses must
  pass; private, metadata, multicast and reserved addresses must remain blocked.
  Recreate n8n after this Compose change before running a live report.

### docs: finish setup and milestone handoff
- What: Updated the README, private seed capture, final demo links, Gemini setup,
  n8n import instructions and cold-worker acknowledgement guidance.
- Why: A fresh reviewer needs a complete path through the finished PoC without
  earlier conversation context or stale milestone checkpoints.
- How to check: Follow the setup/demo guides. Local Docker validation passes 343
  Python tests with 89.22% application coverage; verify final CI before merging.

### fix: support explicit Gemini thinking levels
- What: Added an optional validated GEMINI_THINKING_LEVEL setting for initial and
  repair requests. Blank preserves provider defaults; Anthropic is unaffected.
- Why: The live Hydrogen setup defaults to high thinking, which can exhaust the
  bounded request budget before producing a report. Expose the supported latency
  control without hard-coding a model, increasing paid budgets or changing providers.
- How to check: Run n8n inference tests for omitted, valid and invalid settings,
  both request stages and Anthropic isolation; rebuild the export before use.

### build: refresh the workflow for Gemini thinking configuration
- What: Regenerated the single workflow export and documented the optional control.
- Why: Imported workflows must contain the same tested request builders as source.
- How to check: Workflow/schema drift checks, credential scan and n8n JavaScript
  tests pass. A live minimal structured request with the low setting returned STOP;
  this establishes inference access, not yet a completed competitive report.

### fix: allow bounded time for live structured inference
- What: Extended only inference HTTP calls from 120 to 240 seconds for both adapters.
  Research/callback timeouts stay ten seconds and the workflow stays at ten minutes.
- Why: Repeated live reports finished at roughly 145 seconds (research plus the
  two-minute inference deadline), while small structured Gemini requests succeeded.
- How to check: Workflow tests assert each node's appropriate timeout. Retry limits,
  the single repair branch and the backend deadline are unchanged; rerun the live demo.

### build: refresh bounded inference timeouts in the workflow
- What: Regenerated the importable graph with the four-minute provider-call limit.
- Why: Keep the delivered n8n JSON synchronized with the tested assembler.
- How to check: Run workflow drift and credential checks plus the pinned JavaScript
  suite; import/publish the export and retain the overall ten-minute workflow deadline.

### fix: include the complete report contract in inference prompts
- What: Added the full validation schema to initial and repair prompts for both
  providers, alongside the provider-compatible grammar; regenerated the export.
- Why: The provider grammar drops bounds it cannot enforce. Live malformed reports
  exposed that the model's prompt also needed the exact lengths, counts and ranges,
  including the twenty-item limitations cap, to repair against the real contract.
- How to check: Inference tests verify both adapters and both stages receive the
  original schema. Run export drift/credential checks and the real n8n CI workflow.
