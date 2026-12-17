# Design decisions

## Scope and delivery

Build a local hiring-assignment PoC. The deadline is 18 December 2026 at
18:00 IST (16:30 Dubai). M0 establishes the runtime and quality checks;
later milestones implement customer authentication, research and Gmail delivery.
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

The backend selects the authenticated owner's Gmail connection and sends the
report. Customer email tokens never enter n8n workflow inputs. Encrypt refresh
tokens at rest with a key outside the database. Delivery is an explicit request,
uses the recipient fixed at analysis creation, and has its own status history.
Record Gmail's message ID on success; do not equate it with proof of inbox receipt.

## Deferred decisions

- Live inference model: choose from the user's available provider access in M3.
- Google OAuth setup: user checklist and consent before M4 live verification.
- Durable work dispatch, recovery and duplicate-send handling: M2/M4/M5.
- Public research access limits and demonstration inputs: M3.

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
