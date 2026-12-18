# Implementation note

## Architecture and reuse

The PoC runs FastAPI, PostgreSQL 16 and n8n in Docker Compose. FastAPI owns customer
authentication, inputs, persistence, report validation and email delivery. One
published n8n workflow performs research and inference for every customer. The
workflow receives research inputs and an analysis ID, but no customer API key,
recipient or email credential. Signed callbacks return results to the backend.
The same report contract supports Gemini and Anthropic without binding the API to
an agent framework. Additional inference providers need an adapter and tests;
arbitrary providers are not automatically compatible.

PostgreSQL supports atomic state transitions, JSON report storage and relational
ownership constraints. Separate application and n8n databases/users keep workflow
storage out of application tables. Composite foreign keys bind every delivery to
the correct owner's analysis, connection and fixed recipient. Alembic migrations
are tested for upgrade, downgrade and model parity. The database is shared across
customers; this is application-level tenant isolation, not separate tenant databases.

## Research and hallucination controls

Research collects a bounded set of public company pages using native n8n HTTP and
HTML nodes. It checks robots rules, spaces requests, blocks private destinations,
skips redirects and does not execute website JavaScript or bypass login/paywalls.
HTML is stripped and excerpts are capped before inference. Dynamic, redirected or
blocked sites may therefore have sparse evidence. This is a small research sample,
not a comprehensive crawl or independent verification of a company's claims.

The prompt treats page text as untrusted evidence and requires source references,
explicit missing information, and separate fact/interpretation labels. Both adapters
request structured JSON. Malformed output gets at most one repair call to the same
provider; quota/authentication failures do not switch providers or enable billing.
Backend Pydantic validation checks report shape, company/competitor alignment and
source membership. Source membership cannot prove that every generated claim is
entailed by its citation; human review remains necessary. JSON, Markdown and escaped
HTML are rendered from the same validated report, with comparison tables and limits.

## Authentication and delivery

Without a login UI, each customer uses a bearer API key as its application identity.
The key contains a UUID locator and 256-bit random secret. Only a peppered HMAC hash
is stored; customer-supplied IDs cannot choose the owner. Queries include the verified
owner, and foreign resources return 404. The A/B seed is a demo provisioning tool,
not a two-customer limit. Adding customers requires provisioning additional rows/keys;
self-service signup, key rotation and administration are follow-ups. Per-customer
keys do not belong in the server's `.env`.

Each customer selects one active Gmail or Brevo connection. Gmail verifies identity
through OAuth; Brevo verifies access to the requested sender. The backend encrypts
refresh tokens/API keys with customer/provider binding and never sends them to n8n.
Local ignored setup files are convenience inputs, not a production secret store.
The stable encryption master key and API-key pepper must be protected and backed up.

An analysis fixes its recipient at creation. A separate authenticated delivery POST
uses that recipient and the owner's connection; callers cannot override sender,
recipient or provider. Sender and recipient must differ. Atomic claims and database
constraints prevent concurrent duplicate sends. Email failure leaves the report
available. Provider acceptance is recorded with a message ID; only checking the
actual recipient inbox establishes arrival. Brevo may rewrite free-domain From
addresses. Sharing a Brevo test account can demonstrate app-level selection, but
does not isolate those credentials from each other inside Brevo.

## Reliability, verification and follow-ups

Analyses move from queued to running, then completed or failed; deliveries have a
separate queued/sending/sent/failed lifecycle. Dispatch retries only connection
failures and explicit throttling. Read/write uncertainty is not replayed. Callbacks
use timestamped HMAC signatures and idempotent terminal handling. A reaper marks
abandoned jobs failed and uncertain sends unknown. In-process background work can
be lost during a crash; the PoC records that failure instead of promising durable
execution. The workflow serializes production executions, which bounds provider
pressure but limits throughput and can consume queued work's deadline.

API errors use stable codes and safe messages. Generated request IDs correlate
allowlisted JSON events without logging raw request bodies, secrets or reports.
Tests cover PostgreSQL constraints/migrations, authorization, A/B isolation,
callback signatures, failures, encryption and both email providers. CI also executes
the actual n8n engine with offline pages and both inference adapters, scans history
for secrets, builds the runtime and publishes verified main revisions. Offline
success is not evidence of live inference or inbox delivery; the demo guide records
those separately.

Production work would add durable jobs/outbox dispatch, reconciliation for uncertain
provider outcomes, managed secrets and rotation, onboarding/rate limits, stronger
tenant defenses, retention controls, external n8n runners, streaming fetch caps,
observability and more rigorous claim/evidence evaluation. Docker loopback ports and
trusted local editors are intentional PoC assumptions, not an internet deployment.
