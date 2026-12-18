# Docker demonstration

Complete the [README setup](../README.md), publish the [n8n workflow](n8n.md),
and configure inference before starting. Sending additionally requires each
customer's active [Brevo](brevo.md) or [Gmail](gmail.md) connection. All commands
run from the repository root. The demo uses curl inside the development container;
no host Python, Node, Bash or curl installation is required.

## Prepare private inputs

Use each customer's saved application key. For Brevo, the existing `.env.brevo-a`
and `.env.brevo-b` files work directly. For Gmail, create ignored `.env.demo-a` and
`.env.demo-b` files containing `CUSTOMER_API_KEY=` and fill in the corresponding
saved keys. These keys authenticate customers to this app; they are separate from
provider credentials and the shared server `API_KEY_PEPPER`.

The default API address inside Docker is `http://api:8000`. A private customer file
may override `API_BASE_URL`; remote addresses require HTTPS. No provider key or
sender address is passed by the demo: delivery uses the customer's saved connection.

Copy the templates to ignored files. PowerShell:

```powershell
New-Item -ItemType Directory -Force .tmp | Out-Null
Copy-Item examples/customer-a.json .tmp/demo-input-a.json
Copy-Item examples/customer-b.json .tmp/demo-input-b.json
```

Bash equivalent: `mkdir -p .tmp`, then `cp examples/customer-a.json .tmp/demo-input-a.json`
and `cp examples/customer-b.json .tmp/demo-input-b.json`.

Edit only the private copies. Replace each `recipient_email` with an inbox you can
inspect, different from that customer's sender. Temporary inboxes are suitable for
public demonstration data if they accept mail and remain available. Recipients
cannot be changed after creation. The templates use [Notion](https://www.notion.com/),
[Coda](https://coda.io/) and [ClickUp](https://clickup.com/) with different main
companies and priorities. Source access and names can change; the report must
disclose unavailable evidence rather than invent facts.

## Generate and review

With only one sender configured, start with Customer A:

```sh
docker compose build dev
docker compose run --rm --no-deps dev bash scripts/demo.sh --customer-a .env.brevo-a --input-a .tmp/demo-input-a.json --run-dir .tmp/demo-a
```

For the full A/B demonstration, use a new directory and both customer files:

```sh
docker compose run --rm --no-deps dev bash scripts/demo.sh --customer-a .env.brevo-a --customer-b .env.brevo-b --input-a .tmp/demo-input-a.json --input-b .tmp/demo-input-b.json --run-dir .tmp/demo-ab
```

Each new run starts real inference and consumes your configured provider's quota.
The runner verifies identities, submits each analysis once, prints status changes,
and downloads `a-report.json`, `a-report.md`, `a-report.html` (and B equivalents).
The A/B mode also verifies both owners get 404 for the other owner's analysis,
all report formats and delivery history. It performs no cross-customer writes.

Open the saved reports privately. Check the main company, both competitors,
sources, pricing caveats, missing information and fact/interpretation labels.
Email stays `not_requested`. Run directories are ignored by Git and contain
reports and IDs, never customer credentials. Keep them private; delivery metadata
will contain sender and recipient addresses. Run only one process per directory.

To resume after a terminal interruption or polling deadline, reuse the same directory:

```sh
docker compose run --rm --no-deps dev bash scripts/demo.sh --customer-a .env.brevo-a --customer-b .env.brevo-b --input-a .tmp/demo-input-a.json --input-b .tmp/demo-input-b.json --run-dir .tmp/demo-ab --resume
```

Saved analysis IDs are reused. If the earlier process stopped before starting B,
its original input is still needed. A request with an unknown outcome is never
automatically repeated. Inspect API logs/state before choosing a new directory.
The runner defaults to 900 seconds per analysis; `--timeout` accepts 1–1800.

## Send explicitly and verify inboxes

After reviewing the reports and recipients, this command sends actual email:

```sh
docker compose run --rm --no-deps dev bash scripts/demo.sh --customer-a .env.brevo-a --customer-b .env.brevo-b --run-dir .tmp/demo-ab --resume --send-email
```

For the single-customer run, omit `--customer-b` and use `.tmp/demo-a` instead.
The runner polls delivery status and saves `a-delivery.json` / `b-delivery.json`.
An existing delivery is inspected without creating another. Failed or uncertain
sends stop the command; it does not retry them automatically. Follow the
[failure and recovery guide](reliability.md) before any manual retry.

`sent` plus a provider message ID proves provider acceptance. Check the recipient
inbox and spam folder separately. For Gmail, inspect that sender's Sent folder;
for Brevo, inspect Transactional Logs. Record the actual From address: Brevo may
rewrite free email domains, as explained in its setup guide.

## Equivalent curl requests

The runner performs these HTTP operations for each owner. For a manual walkthrough,
open a Docker Bash shell with `docker compose run --rm --no-deps dev bash`.
Read the saved app keys privately; do not enable shell tracing or use curl `-v`:

```bash
read -rsp 'Customer A application key: ' CUSTOMER_A_API_KEY
printf '\n'
read -rsp 'Customer B application key: ' CUSTOMER_B_API_KEY
printf '\n'
api_a() {
  printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "$CUSTOMER_A_API_KEY" |
    curl --disable --silent --show-error --max-time 45 --header @- "$@"
}
api_b() {
  printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "$CUSTOMER_B_API_KEY" |
    curl --disable --silent --show-error --max-time 45 --header @- "$@"
}
api_a http://api:8000/me
api_b http://api:8000/me
api_a --data-binary @.tmp/demo-input-a.json http://api:8000/analyses
api_b --data-binary @.tmp/demo-input-b.json http://api:8000/analyses
# Set these to the returned IDs; do not repeat the POSTs while polling.
ANALYSIS_A='<A analysis UUID>'
ANALYSIS_B='<B analysis UUID>'
api_a "http://api:8000/analyses/$ANALYSIS_A"
api_b "http://api:8000/analyses/$ANALYSIS_B"
# After completed, download all formats for both owners.
for format in json markdown html; do
  api_a "http://api:8000/analyses/$ANALYSIS_A/report?format=$format" --output ".tmp/a-report.$format"
  api_b "http://api:8000/analyses/$ANALYSIS_B/report?format=$format" --output ".tmp/b-report.$format"
done
# These must return 404.
api_a --write-out '\nHTTP %{http_code}\n' "http://api:8000/analyses/$ANALYSIS_B"
api_b --write-out '\nHTTP %{http_code}\n' "http://api:8000/analyses/$ANALYSIS_A/report?format=json"
```

Only after reviewing reports and recipients, send and inspect the histories:

```bash
api_a --request POST "http://api:8000/analyses/$ANALYSIS_A/deliveries"
api_b --request POST "http://api:8000/analyses/$ANALYSIS_B/deliveries"
api_a "http://api:8000/analyses/$ANALYSIS_A/deliveries"
api_b "http://api:8000/analyses/$ANALYSIS_B/deliveries"
unset CUSTOMER_A_API_KEY CUSTOMER_B_API_KEY
exit
```

Do not manually repeat a delivery POST to check status. Poll its GET endpoint.
The automated runner handles saved IDs and interruption recovery for you.

## Recording checklist

- Show healthy Docker services and the one published n8n workflow without secrets.
- Show distinct A/B identities and separate inputs; do not expose bearer keys.
- Show queued/running/completed states and all three report formats.
- Show source links, unavailable fields, fact/interpretation labels and limitations.
- Show A/B cross-owner 404s and separate analysis/delivery statuses.
- After explicit sends, show provider message IDs and actual inbox evidence for A/B.
- Reproduce a failure from [reliability.md](reliability.md), including recovery.
- State which checks used offline fixtures and which used live accounts.

Automated tests exercise both inference adapters and both email adapters with
fixtures. They cannot establish live model availability or actual inbox arrival.
