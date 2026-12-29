# Milestone 7 — contextual ads and Fuellytics Sans Pub

The implementation is available locally at `/account`. Real payment acceptance,
email delivery and advertising campaigns remain disabled until their actual
configuration is supplied. No Stripe key, SMTP credential, merchant identity or
advertiser was invented. No real payment, email or ad campaign was created.

## Advertising and privacy

Only first-party contextual sponsorship is supported. There are no advertising
SDKs, tracking pixels, personalized targeting or impression IDs. Optional
consent-gated audience metrics record aggregate impressions and clicks, not
billable events or revenue. The administration page `/admin/advertising` edits
a sponsored campaign and accepts bounded, locally served PNG uploads or paths
under `/static/ads/`. The saved override takes precedence over environment
configuration, including when disabled. Campaigns cannot inject HTML/JavaScript
or load third-party images. External sponsored links are HTTPS, have no referrer
and use `sponsored noopener noreferrer`. See [advertising administration](advertising-admin.md).

The two placements are the bottom of the loading splash and the bottom of a
station's scrollable content, after useful information and sources. Their fixed
100 px frame prevents creative-related layout changes. Rendering never waits
for an ad and never imposes a minimum splash duration. Map movements and station
clicks do not reopen the splash. There is no cookie-based advertising capping.

Server-verified ad-free devices receive no campaign in the root bootstrap or
advertising API. The frontend creates no ad container for them. Existing slots
are removed when entitlement status is refreshed on page visibility changes.
Client local-storage `premium` flags have no authority.

Audience measurement is off by default. No analytics UUID or request is created
before authorization. The choice can be changed via Confidentialité on the map,
inside station details, on the account page or in `/about#privacy`. It lasts 180
days. Withdrawal stops measurement immediately, removes the local UUID and
persists the refusal. The server independently rejects events without consent
and whitelists event fields, excluding coordinates, search text and arbitrary
payloads. Vehicle/fuel preferences remain local functional settings.

Adding a third-party advertising network later requires a separate provider and
consent review; this implementation does not silently treat an analytics choice
as consent for advertising trackers.

## Configuration

Use RobCore's secret management or the ignored local `.env`. Public examples in
`.env.example` contain no secrets. Restart the HTTP app after changing settings.

| Setting | Purpose |
| --- | --- |
| `PUBLIC_BASE_URL` | Canonical origin, default `http://127.0.0.1:8010`; HTTPS required in live mode |
| `APP_SECRET` | At least 32 random characters; protects rate identities and initial activation derivation |
| `PAYMENTS_MODE` | `test` by default, or explicit `live` |
| `STRIPE_SECRET_KEY` | Matching `sk_test_…` / `sk_live_…` server key |
| `STRIPE_WEBHOOK_SECRET` | Actual endpoint signing secret |
| `LIVE_PAYMENTS_ENABLED` | Must explicitly be `true` for real purchases |
| `SMTP_HOST`, `SMTP_PORT` | Actual configured mail relay; default port 587 |
| `SMTP_TLS_MODE` | `starttls` or `ssl`; unencrypted delivery is rejected |
| `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Relay identity and sender |
| `ADS_ENABLED` | `false` by default; explicit `true` enables a complete valid local campaign |
| `AD_TITLE`, `AD_TEXT`, `AD_URL` | Sponsor copy and HTTPS destination |
| `AD_IMAGE` | Optional local `/static/ads/…` creative |

Test Checkout can be used with actual Stripe sandbox keys. Live Checkout also
requires working mail configuration, an HTTPS public origin and the explicit
live switch. The public status response contains readiness flags, never keys.
Without payment configuration, the product page clearly says the purchase is
not yet available. Test payments are labelled as tests, not real purchases.

## Database migration and grants

Revision `0004` adds `user_account`, `entitlement`, `device`, `purchase`,
`magic_link`, `payment_event`, `refunded_payment` and `sensitive_rate` in the
existing RobCore-managed dedicated Fuellytics database. It does not mix these
with RobCore core tables or change station/price tables. Email uniqueness uses
normalized lower-case addresses with a DB check and unique constraint, avoiding
an additional PostgreSQL extension requirement.

Applied with the existing owner handoff:

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/robcore-db.py --role owner run -- 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m alembic upgrade head
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/robcore-db.py run -- 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_monetization_runtime.py
```

The existing runtime role's DML grants were verified for all eight tables. The
HTTP app never calls `create_all`. The first check counted 9,821 stations;
scheduled imports continued and the final check counted 9,823. The latest grants
and count are recorded in `benchmarks/monetization-runtime.json`.
A code rollback can leave these additive tables in place; do not
drop payment/account data to roll back a UI change. Downgrading to `0003` deletes
these tables and requires a reviewed financial-data backup and stopped writers.

## Payment flow and verification

1. `/billing/checkout` creates an order bound to an HttpOnly browser proof and a
   caller request UUID. Stripe receives a server-fixed one-time EUR 200-cent
   price, product and order metadata. No client price or premium flag is trusted.
   Automatic currency conversion and automatic tax additions are disabled so
   the charged total stays EUR 2.00. The merchant must establish the applicable
   tax treatment/accounting and sale information before live launch.
2. Stripe creation uses an idempotency key derived from the persisted order.
   Retries cannot create a second charge for that order. Network failures return
   generic errors; retrying an already paid order resumes activation.
3. `/billing/webhook` verifies the raw-body HMAC and timestamp within 300 seconds,
   checks test/live mode, claims a unique event ID transactionally, then validates
   the order/session IDs, product, paid status, currency and amount.
4. The success page only polls `/billing/activate`; it cannot grant entitlement
   from a redirect. Activation additionally needs the matching browser proof and
   committed paid order. The resulting device cookie is HttpOnly, SameSite=Lax
   and Secure on HTTPS. Only its SHA-256 hash is stored.
5. Duplicate events/orders cannot multiply entitlements. Full refunds revoke the
   right when no other valid purchase remains. Refunds arriving before fulfillment
   are recorded and prevent a later paid event from granting access.

Test and live entitlements, devices and recovery links are isolated even when
they share an email address. A test payment cannot create rights after switching
to live mode. The API does not forward client GPS to Stripe or store it.

## Restoration and devices

`/account/recovery` sends a one-use, 15-minute link only for an active purchase.
Responses are generic for known/unknown addresses, including delivery failure.
Email is dispatched after the HTTP response, with bounded TLS SMTP timeouts.
Failed links are invalidated; only a sanitized failure category is logged.
Interrupted delivery can be requested again; there is no durable mail queue yet.

The recovery token is in the URL fragment, which is removed by the account page
before activation. GET/prefetch does not consume it; activation requires an
explicit button and same-origin POST. Only its hash is stored. Each activation
locks the user row before counting non-revoked devices seen in the last 365 days.
At three devices, an email-verified recovery may replace one owned device in the
same transaction. Token consumption and device creation commit together.

Checkout email alone does not authorize inspecting or revoking another device:
email verification is required for cross-device management and replacement.
A device activated from Checkout can revoke itself. A revoked purchase device
cannot be resurrected by replaying its old Checkout activation.

All sensitive actions require an allowed Origin and have shared DB-backed rate
limits using HMAC-derived keys, not stored raw client IPs. Configure trusted
reverse-proxy forwarding correctly at public deployment; do not blindly trust
arbitrary `X-Forwarded-For`. Account/payment responses, including errors, are
private/no-store with Cookie variation and no-referrer policy.

## Verification and remaining activation

- Automated tests exercise signatures, wrong amount/product, replay, duplicate
  events, test/live isolation, paid-order retry, refunds and out-of-order refunds.
- Token expiry/use, session fixation, revocation, privacy-preserving device
  management, expired device slots, three-device limits and replacement are tested.
- PostgreSQL tests passed for concurrent fourth-device rejection, concurrent
  one-use token consumption and webhook/activation idempotency, in disposable
  test schemas separate from live data.
- Browser QA uses an isolated migrated SQLite database and synthetic paid
  fixtures, never real customer data, Stripe payments or email delivery.
  Desktop/mobile checks cover both entitlement states, the two ad positions,
  immediate consent withdrawal and replacing one of three devices.
  Results: `benchmarks/monetization-ui.json`.

## Commercial activation

On the deployment candidate read `GET /monetization/status` in a fresh
browser session. The response exposes readiness without returning credentials.
Check `payment_mode=test` and `checkout_ready=true` before sandbox Checkout,
and `recovery_ready=true` before verifying restoration on a second device.
These fields indicate configuration readiness. Complete the end-to-end checks
before enabling the offer. Use the same HTTPS origin for Stripe return URLs
and recovery links.

The local deployment has no Stripe/SMTP/campaign credentials configured.
Before calling the milestone commercially active: configure actual sandbox keys
and signed webhook forwarding, verify a full Stripe sandbox Checkout/receipt,
verify mail delivery with an authorized address, supply the real merchant/support
and required privacy/sale information, then deliberately configure live keys and
the live switch. An advertiser/campaign or a reviewed ad network is also needed
for actual advertising revenue. None of those external account actions was done.

Sources: [Stripe fulfillment](https://docs.stripe.com/checkout/fulfillment),
[Stripe webhook verification](https://docs.stripe.com/events/manage-webhook-endpoints),
[Checkout API](https://docs.stripe.com/api/checkout/sessions/create),
[CNIL guidance on optional trackers and contextual advertising](https://www.cnil.fr/fr/cookies-et-autres-traceurs/regles/cookies/FAQ).
