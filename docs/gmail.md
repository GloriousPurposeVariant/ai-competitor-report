# Per-customer Gmail delivery

This guide covers the Gmail adapter. For a test setup using a Brevo API key instead
of Google OAuth, use [Brevo setup](brevo.md). Each customer selects one active
provider by connecting it; switching clears their previous connection's credential.

M4 adds Gmail connection and delivery endpoints. Automated tests use mocked Google
responses and real PostgreSQL. Live consent, Gmail Sent evidence and recipient
inbox checks still require the two demo accounts. No email is sent by setup or CI.

## Google Cloud setup checkpoint

Complete these steps yourself in your Google account. Keep client secrets and
consent URLs private; do not paste them into chat, Git, screenshots or recordings.

1. Create or select a Google Cloud project. Enable **Gmail API** in APIs & Services.
2. Open **Google Auth Platform → Branding** and configure the app name, support
   email and contact email. Choose an **External** audience. Keep the publishing
   status **Testing**, then add the two sender Gmail accounts under **Audience →
   Test users**. Each customer will grant consent using their own account.
3. Under **Data Access**, add `openid`, `email` (shown as
   `https://www.googleapis.com/auth/userinfo.email`) and
   `https://www.googleapis.com/auth/gmail.send`. Do not request full mailbox access.
   See Google's [consent configuration guide](https://developers.google.com/workspace/guides/configure-oauth-consent).
4. Under **Clients**, create an OAuth client of type **Web application**. Add this
   exact authorized redirect URI: `http://localhost:8000/oauth/google/callback`.
   If you changed `API_PORT`, change both the console URI and `GOOGLE_REDIRECT_URI`
   to the same localhost URL. A deployed callback requires HTTPS.
5. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the ignored local `.env`.
   Leave `GOOGLE_REDIRECT_URI` blank for the default above. The Web client secret
   is separate from the Gemini inference key. See Google's
   [web-server OAuth guide](https://developers.google.com/identity/protocols/oauth2/web-server).
6. From the repository, generate any missing local protection keys and update the API:

   ```sh
   docker compose build dev api
   docker compose run --rm --no-deps dev python -m scripts.prepare_gmail_secrets
   docker compose run --rm api alembic upgrade head
   docker compose up -d --wait api
   ```

   The helper writes `EMAIL_TOKEN_ENCRYPTION_KEY` and `OAUTH_STATE_SECRET` into
   `.env` without displaying them. It preserves existing nonempty keys and other
   settings. Back up the encryption key privately together with database backups.
7. Connect Customer A and Customer B using the steps below. Stop if Google blocks
   consent; record only the error code and nonsecret explanation. Do not change
   account policies, publish the app or add a paid service to bypass a blocker.

External apps in Testing receive refresh tokens that expire after seven days when
using Gmail scopes. Reconnect each account after expiry. Workspace administrator
policies can also prevent consent. See Google's
[refresh-token expiration rules](https://developers.google.com/identity/protocols/oauth2#expiration).

## Connect each customer

Use the private API keys saved during the README's seed step. In PowerShell,
with Customer A's key already in the private process environment:

```powershell
$gmailHeaders = @{Authorization = "Bearer $env:CUSTOMER_A_API_KEY"}
$gmailLink = Invoke-RestMethod http://localhost:8000/connections/gmail/start -Headers $gmailHeaders
Start-Process $gmailLink.authorization_url
```

The browser is intentionally opened for your consent. Choose Gmail A and grant
all requested permissions. The callback displays only connection metadata, including
the verified sender address. Check that it is the intended account. A consent link
expires in ten minutes, works once and belongs to the authenticated customer who
created it. Starting again invalidates that customer's unused previous link.
Treat the URL as a private connection capability: never send it to another person.

Repeat with `CUSTOMER_B_API_KEY` and choose Gmail B. Existing browser sign-in does
not choose the backend customer: the API key used for `/start` does. Verify both:

```powershell
Invoke-RestMethod http://localhost:8000/connections -Headers $gmailHeaders
```

Alternatively, authorize at `http://localhost:8000/docs`, call
`GET /connections/gmail/start` and open its URL privately. Reconnect through the
same flow after revocation/expiry. Successful reconnect creates a new connection
and clears the previous active row's encrypted refresh token.

`DELETE /connections/{connection_id}` disconnects locally, clears the stored
credential and invalidates unused consent links. It does not revoke the app's
Google grant; use Google Account's third-party connections page for that. Consent
exchange or a send already in progress may finish. A/B connection lists and
disconnects are owner-scoped; another customer's ID returns 404.

## Send a completed report

Create an analysis with a recipient different from its customer's sender address.
Wait until `GET /analyses/{id}` reports `completed`. Then explicitly request send:

```powershell
$analysisId = "REPLACE_WITH_COMPLETED_ANALYSIS_ID"
Invoke-RestMethod "http://localhost:8000/analyses/$analysisId/deliveries" -Method Post -Headers $gmailHeaders
Invoke-RestMethod "http://localhost:8000/analyses/$analysisId/deliveries" -Headers $gmailHeaders
```

Bash/curl equivalent (private environment variables already set):

```sh
curl -X POST -H "Authorization: Bearer $CUSTOMER_A_API_KEY" \
  "http://localhost:8000/analyses/$ANALYSIS_A_ID/deliveries"
curl -H "Authorization: Bearer $CUSTOMER_A_API_KEY" \
  "http://localhost:8000/analyses/$ANALYSIS_A_ID/deliveries"
```

POST accepts no overrides; an optional empty `{}` body is allowed. It returns
202 with `delivery_id` and `queued`. GET reports `queued → sending → sent | failed`
and safe timestamps/errors. `sent` requires a Gmail message ID; it means Google
accepted the message, not confirmed inbox arrival. The email contains plain-text
and HTML versions of the saved report, sent using that customer's verified account.
The recipient is the address fixed at analysis creation. Gmail tokens stay in the API.

Check Gmail A's Sent folder for A's report and chosen recipient. Repeat for B with
B's key, report, sender and separate recipient. Confirm that using A's key with
B's analysis returns 404 for delivery POST and GET. Record nonsecret message IDs
and the actual Sent/inbox evidence separately; mocks do not demonstrate delivery.

## Failures and retry limits

| Outcome | API behavior | Next step |
| --- | --- | --- |
| Invalid/expired/replayed consent link | 400 `oauth_invalid_state` | Start a new link |
| Missing Google/local key configuration | 503 `gmail_not_configured` | Finish private `.env` setup |
| Report unfinished / no active connection / same recipient | 409 with a specific code | Fix the prerequisite |
| Revoked or expired refresh token | Delivery fails `email_auth_failed`; connection becomes `error` | Reconnect, then explicitly request delivery again |
| Google rate limit or definite rejection | Delivery fails with a safe code | Correct the cause and explicitly retry |
| Send timeout, server error or malformed send result | Delivery fails `email_delivery_unknown` | Check Gmail Sent; automatic/API resending of this analysis is blocked |
| Existing queued/sending/sent delivery | 409; no second send | Read the existing delivery |

Analysis status and report content remain unchanged by delivery failures. The
reaper fails abandoned queued deliveries after one minute; these can be explicitly
requested again. Sending work older than five minutes becomes unknown. There is
no automatic email retry, including after process crashes or a database failure
following provider acceptance. If an outcome is unknown, verify Gmail and handle
any necessary resend manually. Message-ID is for correlation, not deduplication.

For a live failure demonstration, revoke this app in one demo account's Google
settings, request delivery for a new completed report, and check `email_auth_failed`
with analysis still `completed`. Reconnect afterward. This account action is manual.

## Encryption, logging and key rotation

Fernet protects refresh tokens, Brevo API keys and temporary PKCE verifiers at rest. The encrypted
envelope also binds the customer and purpose; copying ciphertext between owners
fails validation. The HMAC state secret is separate. Access tokens exist only during
Google requests. Backend queries and foreign keys enforce ownership independently.

Compose passes Gmail configuration only to the API. n8n never receives Google
credentials. Runtime Uvicorn access logs are disabled because OAuth callback URLs
contain code/state. Any future reverse proxy must also avoid logging these query
strings. Provider error bodies and SQL parameters are not emitted by this flow.

Do not replace `EMAIL_TOKEN_ENCRYPTION_KEY` casually: existing ciphertext then
becomes unreadable. For a deliberate rotation, pause API delivery/consent, back up
the database and old key privately, decrypt each stored envelope with the old key,
verify its customer/purpose, and re-encrypt under the new key in a controlled
migration. Update `.env` only after all rows are migrated; retain the old key until
verification and rollback planning are complete. Invalidate pending consent links
and restart the API. An administrative rotation command is a follow-up; this PoC
does not silently rotate keys. Changing `OAUTH_STATE_SECRET` invalidates pending links.
See [Fernet's key-rotation guidance](https://cryptography.io/en/latest/fernet/).

## Offline checks

```sh
docker compose run --rm dev
docker compose run --rm --no-deps dev mypy --no-incremental app scripts migrations
```

The suite covers two owners, encrypted credentials, one-time consent, PKCE, MIME,
revoked tokens, fixed recipients, mismatched identities, concurrent sends and
timeout cleanup. CI uses no Google accounts or real provider credentials.
