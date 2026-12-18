# Working agreement

These instructions apply to people and coding assistants working in this repo.
The user's instructions take precedence. Keep the PoC small and explain decisions.

## Review workflow

- One milestone per branch and PR, named `m<N>-<short-name>`, based on `main`.
- Stop after opening the milestone PR. Wait for the user's merge confirmation
  before starting the next milestone, unless they explicitly request stacking.
- One feature per Conventional Commit. Aim for five files or fewer per commit.
  Put generated dependency lockfile changes in a separate commit when useful.
- Every commit must pass the checks applicable at that stage.
- Record each commit in `docs/BUILD_LOG.md`: What, Why, and How to check.
- PR sections: Summary, What changed, Why (design decisions), How to test
  (exact commands/curl), Risks / follow-ups.

## Product boundaries

- Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2, Alembic, PostgreSQL 16.
- Run the complete local stack and development checks through Docker Compose.
- One n8n research workflow serves every customer.
- Inference provider and model are configurable; support Gemini and Anthropic.
  Allow the user's available free-tier access. Never fall back to paid inference.
- Customer identity comes only from a verified API key, never request data.
- Scope customer queries to the authenticated owner; hide other owners with 404.
- Support Gmail OAuth and Brevo API-key adapters behind the shared email interface.
  Each customer selects one active connection; never fall back between providers.
- Email credentials stay in the backend. Use the owner's connection and the recipient
  fixed when the analysis was created. Analysis and delivery statuses are separate.
- Facts need collected source evidence. Missing information is unavailable.

## Secrets and external steps

- Never commit or print real secrets, including in logs, fixtures or exports.
- `.env` is local and ignored. `.env.example` lists variable names without values.
- Ask the user to place required credentials in `.env`; never ask for them in chat.
- Ask before paid services, stack changes, or Google account/consent setup.
- Give a short numbered checklist and wait when Google console, Gmail test users,
  or n8n UI work requires the user.

## Milestones

M0 bootstrap and CI/CD; M1 data and auth; M2 analysis API and callbacks;
M3 n8n research and reports; M4 Gmail/Brevo connections and deliveries;
M5 reliability and isolation; M6 documentation and demo.

Do not claim that mocked integrations demonstrate live email delivery.
