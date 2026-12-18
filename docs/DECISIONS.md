# Design decisions

## Email provider change requested during M4

Support Gmail and Brevo behind `EmailProvider`. Gmail uses customer OAuth consent;
Brevo uses a customer-supplied API key and an active verified sender. Provider HTTP
calls live in adapters; the worker retains common ownership checks, encrypted
credentials, recipient binding, atomic statuses and duplicate prevention.

Keep one active connection per customer across providers. Connecting a new account
explicitly replaces the prior connection; a delivery cannot supply an alternate
provider, connection or recipient. Existing deliveries retain their original
connection ID, so a reconnect cannot redirect a queued send through a different account.
There is no automatic provider fallback or email retry after an uncertain outcome.

Migration 0003 renames Gmail-specific storage columns without changing ciphertext.
Encryption binds customer and credential purpose, distinguishing Gmail refresh tokens
from Brevo keys. Compatibility ORM aliases retain existing Gmail callers. Downgrade
refuses to discard non-Gmail connections. Provider credentials are never given to n8n.

Dedicated test accounts and temporary recipient inboxes are allowed for the PoC.
Brevo may rewrite free sender addresses; record the actual From header and disclose
that behavior. Provider acceptance and message IDs do not prove recipient delivery.
Two senders in one Brevo test account demonstrate app-level selection, while separate
provider accounts are needed to demonstrate independent provider credential boundaries.

## Scope and delivery

Build a local hiring-assignment PoC. The deadline is 18 December 2026 at
18:00 IST (16:30 Dubai). M0 establishes the runtime and quality checks;
later milestones implement customer authentication, research and email delivery.
Each milestone is a separate reviewed PR. No production deployment is planned.

## Docker is the execution environment

Python 3.12, PostgreSQL 16 and n8n run in Docker. Tests and maintenance commands
must also run in containers, so host Python or Node installations are optional.
Use uv and a committed lockfile for reproducible Python dependencies.

## PostgreSQL

Customers, connections, analyses and deliveries have ownership relationships
that benefit from foreign keys and transactions. JSONB stores variable report
content without losing these constraints. Use separate application and n8n
databases and database users; n8n must not read customer email credentials.

## Provider-independent inference

n8n owns research and LLM calls. A common evidence and report contract separates
provider-specific HTTP requests from the rest of the workflow. Configure provider
and model through the environment. Support Gemini and Anthropic without assuming
a paid plan. Bound requests and handle quota errors; never silently change provider
or start paid inference. Optional search is disabled unless explicitly configured.

## Result callbacks and rendering (M2/M3)

Use HMAC-authenticated callbacks instead of repeatedly polling n8n. A timeout
reaper handles missing callbacks. Atomic transitions protect finished results.
The backend validates report data and renders Markdown/escaped HTML from the same
accepted report. Source URLs must match collected evidence; URL membership alone
does not prove that the evidence supports a claim.

## Customer email (M4)

The backend selects the authenticated owner's email connection and sends the
report. Customer email credentials never enter n8n workflow inputs. Encrypt provider
credentials at rest with a key outside the database. Delivery is an explicit request,
uses the recipient fixed at analysis creation, and has its own status history.
Record the provider's message ID on success; do not equate it with proof of inbox receipt.

## Deferred decisions

- Live inference model: user configures an available structured-output model privately.
- Google OAuth setup: user checklist and consent before M4 live verification.
- Durable work dispatch, recovery and duplicate-send handling: M2/M4/M5.
- Public demonstration inputs: select canonical URLs that permit this small crawler.

## M1: identity and database constraints

Keys contain a public customer UUID locator plus 32 random bytes. Store only an
HMAC-SHA256 digest using a separate environment pepper. This is keyed SHA-256;
random high-entropy API keys do not need password-style hashing. Compare digests
with `hmac.compare_digest`. Never accept a request customer_id as identity.

`GET /me` is a small verification endpoint for M1 and returns an explicit allowlist
of public identity fields. All resource APIs in later milestones must reuse the
authentication dependency and add authenticated-owner filters. M1 does not claim
to implement report access controls for endpoints that do not yet exist.

Use composite foreign keys to prevent a delivery from mixing owners or replacing
an analysis recipient. A partial unique index allows one active Gmail connection
per owner while retaining revoked/error records. A sent delivery needs a provider
message ID and timestamp. Transactional status transitions remain M2/M4 work.

The two demo customer IDs are stable. A transaction-level advisory lock serializes
seed runs; successful repeats never rotate or reveal existing keys. Keys are printed
only after commit. Changing the pepper requires reissuing every key; preserve it
like the database's encryption configuration. Lost keys are not recoverable.

Migrations run explicitly through the runtime image. Do not create tables at API
startup. Tests migrate isolated schemas, exercise constraints there, then remove
only those generated schemas. Production data is never a test fixture.

## M3: evidence, providers and rendering

Use one graph with native n8n HTTP/HTML nodes and small JavaScript helpers. Generate
the import artifact from reviewed helpers and a Pydantic schema export, then
reconcile the user's UI review/export before marking the milestone complete.
The CLI import and actual offline engine executions are automated in CI; they
verify wiring but do not demonstrate live inference.

Keep report validation and rendering in FastAPI so JSON, Markdown and HTML share
the same accepted data. Enforce exact company order, required comparison dimensions
and collected source membership. Remove unsupported factual claims and add a
limitation. Render prose as escaped text and label interpretation explicitly.
The backend cannot establish semantic truth from source membership alone.

Use official HTTP APIs for Gemini and Anthropic, selected by environment. Native
structured-output grammar reduces malformed JSON; the backend remains the final
validator. Allow only one repair of malformed output. Quota/refusal/truncation
errors never trigger another provider or automatic inference retry.

Research is deliberately small: robots rules, serial requests, fixed official-site
paths, no redirects or browser execution, and per-company excerpt budgets. This
reduces collection coverage and must be disclosed in each report. Native n8n SSRF
protection permits only the fixed API host on the private network. The default
callback hostname is therefore part of the bundled Docker/workflow contract.

Disable product execution-data persistence and keep provider keys in environment
expressions. The local editor is trusted; stronger runner isolation and streaming
download caps remain follow-ups. Keep the agreed PostgreSQL 16 stack despite the
pinned n8n runtime's compatibility warning. See [workflow details](n8n.md).
