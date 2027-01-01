# Milestone 7 — contextual ads and Fuellytics Sans Pub

The implementation is available locally at `/account`. Real payment acceptance and advertising campaigns remain disabled until their actual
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

The direct sponsor placement is the bottom of a station's scrollable content, after useful information and sources. Its 100 px frame prevents creative-related layout changes. The short V1-style cosmetic intro is independent of map readiness and contains no ads. Map movements and station clicks do not reopen it. There is no cookie-based advertising capping. The optional AdSense network is separately gated; see activation-v2.md.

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
| `STRIPE_SECRET_KEY` | Matching `rk_test_…` / `rk_live_…` (recommended, Checkout Sessions: Write only) or `sk_test_…` / `sk_live_…` server key. No refunds or payout write permission needed. |
| `STRIPE_WEBHOOK_SECRET` | Actual endpoint signing secret |
| `LIVE_PAYMENTS_ENABLED` | Must explicitly be `true` for real purchases |
| `SMTP_HOST`, `SMTP_PORT` | SMTP relay for automatic purchase recovery and legacy email links; default port 587 |
| `SMTP_TLS_MODE` | `starttls` or `ssl`; unencrypted delivery is rejected |
| `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Relay identity and sender |
| `ADS_ENABLED` | `false` by default; explicit `true` enables a complete valid local campaign |
| `AD_TITLE`, `AD_TEXT`, `AD_URL` | Sponsor copy and HTTPS destination |
| `AD_IMAGE` | Optional local `/static/ads/…` creative |

Test Checkout can be used with actual Stripe sandbox keys. Live Checkout also
requires an HTTPS public origin and the explicit live switch. SMTP is not required to purchase, but is required for automatic recovery. The public status response contains readiness flags, never keys.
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
5. Duplicate events/orders cannot multiply rights. New full refunds revoke only the device linked to that purchase, even if other purchases use the same email. Refunds arriving before fulfillment prevent a later paid event from granting access.

Test and live entitlements, devices and recovery links are isolated even when
they share an email address. A test payment cannot create rights after switching
to live mode. The API does not forward client GPS to Stripe or store it.

## Restoration and devices

Each new EUR 2 purchase covers exactly one browser profile / installed PWA,
not a hardware fingerprint. Different profiles on the same physical phone may
have different cookies; the application does not attempt tracking or hardware
identification. Multiple purchases using the same payment email are independent.
A purchase UUID displayed in Settings is a public support reference, never a
login secret. The device cookie is a server-derived random proof, HttpOnly,
SameSite=Lax, Secure on HTTPS, rolling up to one year while status is checked.
Only its hash is stored.

### Automatic recovery (recommended)

The customer enters their Stripe checkout email on /account. The response is
generic whether or not an eligible purchase exists. If it does, the server
sends a 15-minute, single-use magic link via the configured TLS SMTP relay.
Opening the link does not change rights. The customer uses the link to list
only their paid purchases in the current test/live mode, selects one, and
its previous device is revoked atomically when the new device is activated.
Multiple purchases at one email remain independent. Other outstanding links
are invalidated after successful restoration. Historic entitlements retain
their original device limit. Unpaid/refunded purchases cannot be recovered.

### Manual assistance (fallback)

If automatic restoration or email access is unavailable, the user opens a ticket with the payment email, optional
purchase reference, and short description. The response is generic regardless
of whether a purchase matches. Do not collect card data, passwords or recovery
codes in ticket text.

An administrator opens Configuration & monétisation > Tickets d’assistance,
checks the matching purchase and **manually verifies** ownership via a genuine
Stripe receipt or proof that the customer controls the checkout email. Confirm
that verification before issuing a code. Neither an unverified email nor the
UUID is sufficient. The code is shown only once and must be communicated manually
to the verified owner through an approved support channel. For this manual fallback, no email is sent by Fuellytics. The 24-hour code is stored hashed; reissuing invalidates the previous
code. When the customer redeems it, the old browser is revoked and one new
browser is activated atomically; the partial unique index prevents two active
devices for a new purchase. Closing a ticket invalidates unused codes. Expired
and used codes cannot restore access. A user with an already-active purchase
cannot silently replace it with a different purchase in the same browser.

Legacy fulfilled/refunded purchases, and Checkout sessions already created under
the previous policy, retain the previous account-based rights (up to three
devices). Their magic-link endpoints remain functional if SMTP is
configured, and manual support is also available for them. The administrator
must choose an owned legacy device to replace when the old slots are full.
No existing Entitlement or Device is deleted by migration 0010. Do not restore
an old application build to handle newly sold purchases without a data-aware
migration strategy.

All sensitive mutations require same origin, shared DB-backed rate limits where
public, and restricted administrator credentials for ticket review. No moderator
may issue a code. Account/payment responses are private/no-store and no-referrer.
The ticket contains personal contact information; access must stay restricted and
retention set by the merchant's privacy policy.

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
  immediate consent withdrawal and transferring the single-device purchase.
  Results: `benchmarks/monetization-ui.json`.

## Commercial activation

On the deployment candidate read `GET /monetization/status` in a fresh
browser session. The response exposes readiness without returning credentials.
Check `payment_mode=test` and `checkout_ready=true` before sandbox Checkout,
and `automatic_recovery_ready=true` before verifying restoration on a second device.
These fields indicate configuration readiness. Complete the end-to-end checks
before enabling the offer. Use the same HTTPS origin for Stripe return URLs and recovery.

The local deployment has no Stripe/SMTP/campaign credentials configured.
Before calling the milestone commercially active: configure actual sandbox keys
and signed webhook forwarding, verify a full Stripe sandbox Checkout/receipt,
verify the automatic email delivery and transfer, plus manual support fallback, with test evidence, supply the real merchant/support
and required privacy/sale information, then deliberately configure live keys and
the live switch. An advertiser/campaign or a reviewed ad network is also needed
for actual advertising revenue. None of those external account actions was done.

Sources: [Stripe fulfillment](https://docs.stripe.com/checkout/fulfillment),
[Stripe webhook verification](https://docs.stripe.com/events/manage-webhook-endpoints),
[Checkout API](https://docs.stripe.com/api/checkout/sessions/create),
[CNIL guidance on optional trackers and contextual advertising](https://www.cnil.fr/fr/cookies-et-autres-traceurs/regles/cookies/FAQ).

**Pause commerciale :** `PUBLIC_PURCHASE_OFFER_ENABLED=false` masque les promotions Sans Pub et bloque la création de Checkout en test comme en live. Les webhooks, les activations déjà payées, la restauration, les rétractations et l’administration restent opérationnels. Remettre à true lorsque l’offre doit être proposée. Une installation mise à jour sans cette variable conserve le comportement précédent.

**Avantage offert :** l'utilisateur crée explicitement une référence de profil anonyme depuis ses paramètres. L'administrateur recherche la référence exacte et accorde/révoque Sans Pub. Le secret du cookie HttpOnly est distinct du code public, stocké sous forme de condensat. Aucun compte email, aucune transaction Stripe, aucun revenu fictif, ni lien avec les statistiques ; l'avantage reste indépendant du mode Stripe. Profil valable un an, renouvelé lors d’une consultation de son statut à moins de 30 jours de l’expiration ; un cookie perdu nécessite une nouvelle référence et intervention du support. La migration 0015 ajoute la table complimentary_profile (runtime SELECT, INSERT, UPDATE).
