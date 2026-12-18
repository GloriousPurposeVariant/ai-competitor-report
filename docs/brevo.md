# Brevo setup for the PoC

Brevo and Gmail use the same customer, analysis and delivery APIs. Each customer
has one active email connection. Connecting Brevo replaces that customer's previous
connection and clears its credential. Another customer's connection is untouched.
There is no automatic fallback between providers.

Use dedicated test accounts; your personal inbox is not required. A Brevo account
still needs a verified sender and permission to send transactional email. Account
approval, sender restrictions and quotas are controlled by Brevo.

## 1. Prepare a test sender and Brevo API key

1. Create or sign in to a dedicated [Brevo account](https://app.brevo.com/).
   Use a test email account you control and can read for verification.
2. Open **Settings → Senders, Domains & IPs → Senders → Add a sender**. Enter the
   intended From name/address and complete Brevo's verification. Repeat for the
   second demo sender. For separate customer accounts, perform this in each
   customer's Brevo account. See [Brevo's sender setup](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email).
3. If you have a custom domain, authenticate it using the exact DNS records Brevo
   supplies. A domain is optional for connecting in this PoC. When using a free
   address such as Gmail, Brevo may replace the From address with its own sending
   domain. The API's `sender_email` records the verified address requested by the
   app; inspect the received message for the actual From address. See
   [Brevo's sender replacement rules](https://help.brevo.com/hc/en-us/articles/14925263522578-Comply-with-Gmail-Yahoo-and-Microsoft-s-requirements-for-email-senders).
4. Open **Settings → SMTP & API → API Keys & MCP → Generate a new API key**.
   Give it a descriptive test name and save the key privately. The HTTP adapter
   uses an **API key**, not the SMTP key or account password. See
   [Brevo's API-key instructions](https://developers.brevo.com/docs/bolt-new-integration).
   Leave **Create MCP server API key** off: this app uses the standard HTTP API.
   If the setup command reports an SMTP key, generate a standard API key and replace
   only `BREVO_API_KEY` in the private file. Keep the app customer key and sender unchanged.
   See [Brevo's current API-key guide](https://help.brevo.com/hc/en-us/articles/40159485019794-Create-and-manage-your-API-keys).
5. Confirm transactional sending is enabled in Brevo. If the account is awaiting
   review, sender verification is incomplete, or free credits are unavailable,
   resolve that in Brevo. This application does not buy credits or enable billing.

Prefer one Brevo account/key per real customer. For a single-operator PoC, two
verified senders in one test account can demonstrate app-level sender selection,
but keys from that account can access its other senders at Brevo. Do not present
that arrangement as independently isolated provider accounts. The backend still
binds each encrypted key and selected sender to the authenticated app customer.

## 2. Update the Docker API

After checking out the reviewed M4 changes, run from the repository:

```sh
docker compose build dev api
docker compose run --rm --no-deps dev python -m scripts.prepare_gmail_secrets
docker compose run --rm api alembic upgrade head
docker compose up -d --wait api
```

The existing helper name is retained for compatibility. It privately prepares
`EMAIL_TOKEN_ENCRYPTION_KEY` for either provider and the optional Gmail state key.
Existing values are preserved. Brevo does not require `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET` or Gmail consent. Migration 0003 preserves Gmail credentials
while adding provider-neutral storage. Do not downgrade it while Brevo rows exist.

Use the Customer A/B API keys from the README's seed step. If customers have not
been created, capture the one-time output privately instead of displaying it.
PowerShell:

```powershell
New-Item -ItemType Directory -Force .tmp | Out-Null
docker compose run --rm api python -m scripts.seed_customers | Set-Content -Encoding utf8 .tmp/customer-keys.json
```

Open that ignored local file privately. Repeat seed runs preserve existing keys
and cannot recover lost keys; reuse the keys you previously saved.

## 3. Save each customer's connection settings privately

Create `.env.brevo-a` in the repository. It is ignored by Git. Add these names and
fill their values privately; do not paste the completed file into chat or a PR:

```dotenv
CUSTOMER_API_KEY=
BREVO_API_KEY=
BREVO_SENDER_EMAIL=
```

`CUSTOMER_API_KEY` is Customer A's key from this app. `BREVO_API_KEY` is the key from
Brevo's dashboard. `BREVO_SENDER_EMAIL` must match an active verified sender in that
Brevo account. Create `.env.brevo-b` with Customer B's app key, Brevo credential and
a different sender address. No shared provider key is set in Compose or sent to n8n.

Connect both customers:

```sh
docker compose run --rm --no-deps dev python -m scripts.connect_brevo --env-file .env.brevo-a
docker compose run --rm --no-deps dev python -m scripts.connect_brevo --env-file .env.brevo-b
```

The command calls the API on the Docker network, verifies sender access through
Brevo, and prints only public connection metadata. It sends no email. The API
encrypts the key with customer and provider binding. Keep the local files private
or remove them when you no longer need them; the server retains the encrypted key.

For a remote API, set `API_BASE_URL` in that private file to its HTTPS base URL.
The default is `http://api:8000` inside Docker. Google credentials are not needed.

The equivalent API operation is authenticated `POST /connections/brevo` with body
fields `api_key` and `sender_email`. `GET /connections` returns safe metadata.
`DELETE /connections/{id}` removes the local credential; revoke the API key in
Brevo separately if required. A send already in progress may finish.

## 4. Send and verify the demo

1. Choose two recipient inboxes you can inspect. Temporary inboxes can be used if
   they accept the messages and remain available for the demonstration. Some are
   public: use synthetic inputs and public company research, with no private data.
   Receiving services may filter messages; never assume delivery without checking.
2. Create A's analysis with recipient A and B's with recipient B. Each recipient
   must differ from that customer's requested sender address. Research still needs
   the inference configuration and published workflow described in [n8n.md](n8n.md).
3. After each analysis is `completed`, call
   `POST /analyses/{analysis_id}/deliveries` with its owner's app API key.
   An empty body is allowed; recipient/provider/sender overrides are rejected.
4. Poll `GET /analyses/{analysis_id}/deliveries`. `sent` requires Brevo's `messageId`
   and means provider acceptance. It does not establish inbox arrival.
5. Check **Brevo → Transactional → Logs** and both recipient inboxes. Record the
   actual From, recipient, report and message ID. Gmail Sent folders are not evidence
   for mail sent through Brevo. Free-address rewriting must be disclosed in the demo.
6. Verify that A's app key gets 404 on B's analysis, report and delivery endpoints.

The message uses the saved HTML/text report and the saved recipient. Brevo sender
access is rechecked before each send. Invalid keys or a removed sender fail delivery
and mark the connection unavailable; the completed analysis remains readable.
Account/credit issues return a safe error without enabling paid sending. Timeouts
or uncertain provider responses become `email_delivery_unknown` and block automatic
resends. See [delivery retry rules](gmail.md#failures-and-retry-limits).

## Provider boundary and verification limits

`EmailProvider` defines credential authorization and sending. Gmail implements
OAuth refresh plus verified account identity; Brevo implements API-key access to
a verified sender. The worker owns encryption, customer isolation, fixed recipients,
atomic statuses and duplicate prevention. A future provider needs its own adapter,
connection verification and tests; arbitrary SMTP services are not yet supported.

Mocked Docker tests cover both providers, mixed Gmail/Brevo customers, encrypted
storage, sender verification, account failures and A/B isolation. They make no live
provider calls. A live Brevo send requires your setup and chosen recipient inboxes.
