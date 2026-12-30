# AGENTS.md — Fuellytics

## 1. Mission

Fuellytics is a FastAPI + Leaflet web app for finding fuel stations in France, comparing fuel prices, checking availability, and deciding whether driving to a station is actually worth it.

The next major version must prioritize, in this order:

1. Data correctness.
2. Fast refresh and fast map/API responses.
3. Reliable stock-out / rupture information.
4. Correct station identity, position, and brand enrichment.
5. A much better mobile-first map experience.
6. A "true trip cost" feature that tells the user whether a cheaper station is really worth the detour.
7. Sustainable monetization with unobtrusive advertising and a €2 ad-free purchase.
8. Maintainable integration with RobCore infrastructure.

Codex must work incrementally, keep the application usable after every phase, add tests for each important change, and avoid large unverified rewrites.

---

## 2. Current state to preserve

Current repository characteristics:

- Backend: FastAPI / Python / SQLAlchemy.
- Frontend: server-served HTML/CSS/JavaScript.
- Map: Leaflet.
- Database today: SQLite (`fuel.db`).
- Fuel data source: French government fuel-price open-data feed.
- Current app has station map, fuel filters, station details, price history, services, overview/admin functionality, analytics events, and PWA-related assets.
- Existing public routes and URLs should remain compatible unless a migration is explicitly documented.
- Existing admin functionality must not be broken while user-facing pages are being redesigned.

Known technical problems:

- Full refresh can take around 30 minutes.
- Import currently performs database operations inside station/fuel loops.
- `/stations` performs an N+1 query pattern to fetch the selected fuel price for every station.
- Ruptures exist in the backend model/import but are not exposed cleanly/reliably in the main user experience.
- Current price history logic is not an ideal immutable history of actual upstream price changes.
- Station display does not consistently show a brand/name.
- Some station coordinates are inaccurate.
- Current markers are simple circular price bubbles and should be redesigned.
- The app refresh cadence is much slower than the upstream source cadence.
- The scheduler runs inside the application process; this must not remain the long-term production architecture.
- Do not fetch/import a full national dataset as part of normal HTTP application startup.

---

## 3. Hard architecture decisions

### 3.1 PostgreSQL via RobCore

Fuellytics must use the PostgreSQL instance managed by RobCore.

Do NOT mix Fuellytics tables directly into RobCore core tables.

Preferred layout:

- PostgreSQL instance: RobCore managed instance.
- Database: use the existing RobCore PostgreSQL service according to local infrastructure conventions.
- Preferred logical isolation: PostgreSQL schema `fuellytics`.
- Runtime role: dedicated least-privileged role such as `fuellytics_app`.
- Migration role: separate role with schema migration privileges.
- Credentials must come from environment variables / RobCore secrets, never source control.
- Use a single canonical environment variable such as `DATABASE_URL`.
- Use Alembic for schema migrations.
- Do not rely on `Base.metadata.create_all()` as the production migration mechanism.

If RobCore already uses a dedicated database-per-app convention, follow the existing RobCore convention instead of forcing a schema. Inspect RobCore locally before choosing.

### 3.2 Data-source responsibilities

Use the French government fuel feed as the source of truth for:

- station government ID,
- official address,
- fuel prices,
- update timestamps,
- offered fuels,
- services/opening information when available,
- rupture / availability information.

Do not treat third-party brand/location enrichment as more authoritative than the government source for prices or stock state.

### 3.3 Brand and corrected map position

The government feed does not reliably provide a consumer-facing station brand.

Implement enrichment separately.

Store both official and enriched values:

- `official_latitude`
- `official_longitude`
- `display_latitude`
- `display_longitude`
- `location_source`
- `location_confidence`
- `brand_name`
- `brand_source`
- `brand_confidence`
- `brand_updated_at`

Preferred enrichment source for MVP: OpenStreetMap-derived fuel-station data.

Do not bulk abuse public Nominatim or other public endpoints.

Possible implementation strategies, in preferred order:

1. Periodic OSM/Geofabrik extract imported locally and spatially matched.
2. Controlled Overpass queries for bounded/batched enrichment.
3. Paid/geocoding provider only if configuration already exists and quota/cost is explicit.

Matching must be conservative:

- start with nearest `amenity=fuel`,
- maximum match radius approximately 75–120 m,
- increase confidence with matching road/address/postcode/name,
- never overwrite a high-confidence previous match with a low-confidence match,
- keep the official coordinates for audit/debugging.

### 3.4 Background ingestion

The fuel-data refresh must run as a dedicated background job/service, not as part of HTTP application startup.

Preferred production options:

- RobCore-managed cron/container job, or
- dedicated Fuellytics worker service.

Add a PostgreSQL advisory lock so two workers cannot run the same national import concurrently.

---

## 4. Performance targets

These are engineering acceptance targets, not vague goals.

### Import

After PostgreSQL migration and importer rewrite:

- target full national import: < 60 seconds on production hardware,
- stretch target: < 20 seconds,
- absolutely avoid one SELECT per station/fuel,
- one failed station must not abort an otherwise valid full import,
- sync duration and counts must be recorded.

### API

For a typical map viewport:

- `/stations` p95 target: < 300 ms uncached,
- station detail p95 target: < 250 ms uncached,
- no N+1 SQL queries,
- return only fields required by the map,
- use DB indexes that match actual queries.

### Frontend

- map must become interactive without waiting for the national import,
- no artificial 2-second delay before usable content,
- station marker refresh must not recreate every existing marker unnecessarily,
- mobile interaction is the primary UX target.

---

## 5. Proposed PostgreSQL data model

Names may be adjusted to project conventions, but preserve the responsibilities.

### `fuellytics.station`

Core station identity:

- `id BIGINT PRIMARY KEY` — official government station ID
- `postal_code`
- `city`
- `address`
- `station_type` / upstream `pop`
- `services JSONB`
- `opening_hours JSONB`
- `automate_24_24 BOOLEAN`
- `department`
- `region`
- `official_latitude`
- `official_longitude`
- `display_latitude`
- `display_longitude`
- `location_source`
- `location_confidence`
- `brand_name`
- `brand_source`
- `brand_confidence`
- `brand_updated_at`
- `created_at`
- `updated_at`

Indexes:

- latitude/longitude indexes appropriate to bounding-box queries,
- postcode,
- city,
- brand where useful.

PostGIS is recommended later if available in the RobCore PostgreSQL image. Do not block the first migration on PostGIS.

### `fuellytics.station_fuel_current`

One current row per station/fuel:

- `station_id`
- `fuel_type`
- `price`
- `price_updated_at`
- `is_sold`
- `is_available`
- `rupture_type`
- `rupture_started_at`
- `source_seen_at`

Primary/unique key:

- `(station_id, fuel_type)`

This table is what the map should query.

### `fuellytics.fuel_price_history`

Append only when the source price/update timestamp actually changes:

- `id`
- `station_id`
- `fuel_type`
- `price`
- `price_updated_at`
- `observed_at`

Unique constraint should prevent repeated identical upstream observations.

Do not store six identical snapshots per day just because the importer ran six times.

### `fuellytics.rupture_history`

- `id`
- `station_id`
- `fuel_type`
- `rupture_type`
- `started_at`
- `ended_at`
- `last_seen_at`

Rules:

- upsert the same active rupture instead of inserting duplicates every sync,
- close a rupture when the source says it ended/disappeared according to upstream semantics,
- retain history for analytics.

### `fuellytics.sync_run`

Record every import:

- `id`
- `started_at`
- `finished_at`
- `status`
- `source_updated_at` when known
- `download_ms`
- `parse_ms`
- `database_ms`
- `station_count`
- `price_count`
- `rupture_count`
- `insert_count`
- `update_count`
- `error_count`
- `error_summary`

### Monetization tables

#### `fuellytics.user_account`

Store checkout email only for payment/support verification, not login:

- `id UUID`
- `email CITEXT UNIQUE`
- `created_at`
- `last_login_at`

No password/account registration or automated email is required. The checkout creates a purchase UUID for support lookup only.

#### `fuellytics.entitlement` (grandfathered purchases only)

- `id UUID`
- `user_id`
- `type` (`ad_free`)
- `status`
- `provider` (`stripe`)
- `provider_payment_id`
- `purchased_at`

#### `fuellytics.device`

- `id UUID`
- `user_id`
- `device_token_hash`
- `first_seen_at`
- `last_seen_at`
- `revoked_at`

Rule for the €2 purchase:

- one paid purchase UUID = one active browser profile / installed PWA; do not identify hardware,
- independent purchases can use the same checkout email; link Device to Purchase,
- enforce uniqueness of the active device for each new purchase server-side,
- existing paid rights retain previous terms (legacy entitlements are not new purchase rights),
- allow the current device to be revoked; verified support issues a one-use, 24-hour transfer code that revokes the old device on redemption,
- ticket and purchase UUID are references, never credentials; only the code grants transfer,
- never store a raw reusable device secret or transfer code in the DB.

---

## 6. Import rewrite

### Phase A — Benchmark before changing behavior

Before rewriting:

- instrument current importer,
- measure total runtime,
- measure HTTP download time,
- count SQL statements if feasible,
- record number of stations/prices/ruptures,
- save baseline in a short Markdown report or test artifact.

Do not claim an optimization without a before/after measurement.

### Phase B — PostgreSQL migration

Tasks:

- add PostgreSQL driver,
- move DB URL to environment configuration,
- add Alembic,
- create first migration,
- migrate SQLite data only if keeping historical data is valuable,
- otherwise document a clean rebuild from source,
- update README/deployment docs,
- add health check verifying DB connectivity.

Do not commit credentials.

### Phase C — Bulk importer

Rewrite the importer around sets/batches.

Preferred algorithm:

1. Download the source once.
2. Validate top-level response.
3. Normalize all station records into Python structures.
4. Normalize current fuel rows.
5. Normalize ruptures.
6. Open one transaction.
7. Bulk upsert stations.
8. Bulk upsert current fuel rows.
9. Insert history only for genuinely changed source records.
10. Upsert/close ruptures.
11. Commit.
12. Record `sync_run`.
13. Recalculate recap/aggregates separately if still required.

Use PostgreSQL-native `INSERT ... ON CONFLICT DO UPDATE` through SQLAlchemy PostgreSQL dialect.

For maximum performance after the first working version, consider:

- temporary/staging tables + `COPY`,
- SQL merge from staging into production tables.

Never issue a `SELECT` for every station/fuel pair.

### Phase D — Refresh cadence

The official feed updates approximately every 10 minutes.

After importer performance is fixed:

- schedule sync every 10–15 minutes,
- use advisory lock,
- keep serving last known data if upstream is unavailable,
- add stale-data status if no successful sync for a configurable threshold.

---

## 7. Fix station API

Replace the current map endpoint logic with a single query against `station_fuel_current`.

### `GET /stations`

Keep bounding-box behavior, but return enough data for useful markers:

```json
{
  "id": 123,
  "lat": 43.52,
  "lon": 5.44,
  "price": 1.739,
  "fuel": "E10",
  "available": true,
  "rupture_type": null,
  "price_updated_at": "...",
  "brand": "TotalEnergies",
  "location_confidence": 0.95
}
```

Add:

- bbox validation,
- maximum bbox size,
- sensible result limit,
- server-side metrics,
- optional short `Cache-Control`.

Do not compute latest price with one query per station.

### `GET /stations/{id}`

Create/modernize a station detail endpoint returning:

- address,
- display location + optional official location metadata,
- brand,
- current prices for all fuels,
- availability/rupture for all fuels,
- last update per fuel,
- services,
- opening info,
- latest short history / sparkline data.

Keep history endpoint compatibility if existing frontend/admin still uses it.

---

## 8. Rupture / stock-out UX

Rupture information is a primary feature, not an admin-only detail.

Map rules:

- available fuel: normal marker,
- temporary rupture for selected fuel: disabled/grey marker with clear rupture symbol,
- definitive/non-distributed: do not present as a valid station for that selected fuel,
- stale status: show "information ancienne" rather than pretending it is current.

Station card must show, for each fuel:

- price,
- available / rupture,
- rupture type,
- rupture since when when available,
- last price update.

Add a map filter:

- "Masquer les ruptures" enabled by default,
- user may display them explicitly.

---

## 9. Better station brands and positions

### Brand enrichment

Create a background enrichment process separate from price sync.

Never slow the 10-minute price refresh by doing external geocoding/OSM enrichment in the same job.

For every enriched station save:

- chosen name/brand,
- source object ID,
- confidence,
- timestamp,
- reason/match signals if practical.

Use brand logos only when licensing/asset use is acceptable. Otherwise render a clean text brand/initial marker.

### Coordinate correction

If an OSM fuel POI has a high-confidence match:

- keep official coordinates,
- use corrected `display_*` coordinates,
- show no special warning to ordinary users unless confidence is low.

Add future user feedback:

- "Signaler une mauvaise position"
- "Signaler une mauvaise enseigne"

Store reports for moderation; never directly overwrite production coordinates from a single anonymous report.

---

## 10. Marker redesign

Replace the simple circular marker.

### Preferred visual

At normal station zoom:

- map-pin / rounded pill shape,
- dominant content: selected fuel price,
- small brand name/logo/initial,
- subtle freshness/status indicator,
- clear rupture state,
- larger hit area on mobile.

Suggested marker states:

- cheap: positive accent,
- normal: neutral,
- expensive: warning accent,
- rupture: grey/desaturated + strike/alert indicator,
- selected: clear outline/glow, not an extreme scale animation.

Do not calculate marker color purely from the min/max of the current viewport. That makes colors unstable and lets outliers dominate.

Preferred comparison basis:

- percentile or median for selected fuel in a wider local area/department,
- return comparison class from backend: `cheap`, `normal`, `expensive`.

### Zoom strategy — never load national station data unnecessarily

Do NOT use station clustering as the solution for zoom levels 6–10.

Fuellytics already calculates regional and departmental fuel statistics. Reuse those aggregates so the map never downloads thousands of stations when the user is looking at France or a large area.

Required behavior:

- zoom 6–7: display **region-level aggregates only**,
- zoom 8–10: display **department-level aggregates only**,
- zoom >= 11: fetch **individual stations only for the current padded map bounding box**.

At zoom 6–10:

- do not call the individual `/stations` endpoint,
- do not fetch all French stations into the browser,
- reuse the existing region/department recap data,
- reuse the existing `regions.geojson` and `departements.geojson` boundaries,
- color or annotate polygons from the aggregate values for the selected fuel,
- keep the payload small and cacheable,
- switching fuel should fetch only the corresponding aggregate data.

Suggested visual behavior:

- region/departement fill color based on the selected fuel's local price level,
- lightweight label/tooltip with zone name, average price, minimum price and station count where available,
- clicking a region/departement zooms/fits the map to that area instead of loading all stations,
- individual station markers appear only once zoom >= 11.

Do not add Leaflet MarkerCluster/Supercluster merely to display national data. Clustering can still be considered later at zoom >= 11 if an unusually dense viewport needs it, but it is not the low-zoom architecture.

### Aggregate storage optimization

The current recap implementation can remain as a compatibility layer during migration, but the PostgreSQL redesign should avoid recalculating all regional/departemental statistics inefficiently from raw historical rows after every import.

Preferred target:

- `fuellytics.zone_fuel_stats_current`
  - `zone_type` (`france`, `region`, `departement`)
  - `zone_code` / stable identifier
  - `zone_name`
  - `fuel_type`
  - `station_count`
  - `available_station_count`
  - `rupture_count`
  - `avg_price`
  - `min_price`
  - `max_price`
  - `cheapest_station_id`
  - `calculated_at`
- optional daily/history table for overview charts.

Update these aggregates efficiently after a successful import.

Keep existing `/recap` and `/recap/price` endpoints compatible initially if the overview page depends on them.

---

## 11. Station detail redesign

Desktop: side panel.

Mobile: bottom sheet.

Top section:

- brand,
- address,
- selected fuel price,
- availability,
- last update,
- driving distance/time if user location is available.

Primary buttons:

- `Y aller`
- `Calculer si ça vaut le coup`
- optional favorite button later.

Secondary content:

- all fuel prices and ruptures,
- opening information,
- services,
- compact history chart.

Do not let a Plotly chart dominate the mobile station detail panel.

Consider a lightweight sparkline for the main UX and keep the full chart on demand.

---

## 12. "Combien ça coûte d'aller à cette station ?"

This should become a signature Fuellytics feature.

### User profile / local settings

Store locally for anonymous users:

- vehicle fuel type,
- average consumption in L/100 km,
- optional tank capacity,
- default amount to refuel in liters.

If an authenticated ad-free user exists, optionally sync these preferences to the account.

### Exact trip-cost formula

For a selected station:

`trip_fuel_liters = route_distance_km / 100 * consumption_l_per_100km`

`trip_cost = trip_fuel_liters * fuel_price_used_for_trip`

Clarify whether displayed distance/cost is:

- one way, or
- round trip.

Default comparison should use round trip when asking whether a detour is financially worthwhile.

### More useful metric: net saving

Do not stop at "it costs €X to drive there."

Compute:

`pump_saving = liters_to_buy * (reference_station_price - target_station_price)`

`detour_cost = extra_route_distance_km / 100 * consumption * trip_fuel_price`

`net_saving = pump_saving - detour_cost`

Also compute:

`break_even_liters = detour_cost / price_difference`

Show user-facing text such as:

- `Vous économisez réellement 3,42 €`
- `Le détour vous coûte 1,18 €`
- `Rentable à partir de 18 L`
- `Cette station n'est pas rentable pour 30 L`

### Routing strategy

MVP:

- use an existing configured routing provider if available,
- otherwise add a provider abstraction,
- exact route only on station selection / explicit calculation.

To avoid excessive routing API calls:

1. use straight-line distance to shortlist candidates,
2. call route/matrix API only for the best few,
3. cache short-lived route results.

Long term:

- self-host OSRM/Valhalla under RobCore if usage justifies it.

### `Y aller`

Provide direct navigation launch.

At minimum support:

- Google Maps,
- Waze,
- Apple Maps where relevant.

On mobile, a small chooser is acceptable.

The navigation button must work without requiring a Fuellytics account.

---

## 13. Add "Meilleur vrai prix autour de moi"

This feature should rank stations by total financial outcome, not just pump price.

Inputs:

- user position,
- selected fuel,
- consumption,
- liters to buy,
- search radius.

Output:

- target station pump price,
- route distance,
- detour cost,
- net saving,
- estimated travel time,
- availability,
- last update.

Highlight three rankings:

- `Moins cher à la pompe`
- `Meilleur coût réel`
- `Plus proche`

This is a major differentiator and should be prioritized above cosmetic secondary pages.

---

## 14. Ads

Goal: monetize without making the map unpleasant.

### Ad placement 1 — splash/loading banner

There is currently a splash/loading screen.

The intended placement is a **banner integrated at the bottom of the splash/loading view**.

Rules:

- map/data loading continues immediately in the background,
- the ad must not create an artificial minimum waiting time,
- if loading completes quickly, the splash can close normally,
- reserve the banner space so the layout does not jump when the ad arrives,
- no autoplay audio,
- no full-screen forced interstitial,
- do not show a new splash ad for every map movement or station click,
- apply a sensible session/frequency cap if the ad provider allows it.

The splash remains primarily a loading/branding screen; the ad is secondary.

### Ad placement 2 — station-detail banner

When a station opens, place a banner **at the bottom of the station detail panel / mobile bottom sheet**, after the useful station content.

Order should remain approximately:

1. brand/address/status,
2. selected fuel price,
3. `Y aller` and cost-related primary actions,
4. other prices / availability,
5. services / lightweight history,
6. ad banner at the bottom.

Rules:

- never place the ad between the selected price and `Y aller`,
- never cover map controls,
- never cover the bottom-sheet drag/close controls,
- keep a fixed/reserved ad container height where possible to avoid layout shift,
- opening several stations must not produce intrusive overlays,
- entitled ad-free users must not render the ad container at all.

A future third placement may be tested only from analytics, but do not add one by default if these two placements are sufficient.

Avoid:

- modal ads on station click,
- map-covering banners,
- autoplay audio/video,
- forced countdowns,
- ads that visually imitate navigation/action buttons.

Ad implementation must include the consent/privacy behavior required for EU users.

Prefer contextual/non-personalized advertising until a compliant consent setup exists.

---

## 15. €2 ad-free purchase

Recommended product:

**Fuellytics Sans Pub — €2 one-time purchase**

Do not build a password account system just for this.

Preferred flow:

1. User clicks `Retirer les pubs — 2 €`.
2. Stripe Checkout.
3. Checkout email is stored for payment/support verification; purchase UUID is the public support reference.
4. Successful webhook marks that exact purchase paid; other purchases using the same email are independent.
5. Current browser receives an HttpOnly secret device token bound to the purchase.
6. Only one active browser/PWA profile per new paid purchase.
7. For lost cookies or device replacement, user submits a support ticket. Admin verifies ownership independently (receipt/payment email control), issues a private one-use 24-hour code, and redemption revokes the prior device atomically.
8. No access can be recovered with a UUID or email alone. No automated emails required. Existing purchases retain their original terms.

Why this instead of a permanent shareable code:

- recoverable after lost browser data,
- less likely to leak publicly,
- easier support,
- easier payment verification/refund/reconciliation,
- still extremely low-friction.

Do not trust a frontend-only "premium=true" flag.

Ad-free status must be server-verifiable.

### Stripe requirements

- validate webhook signature,
- make webhook processing idempotent,
- persist provider IDs,
- never expose Stripe secret key,
- support local/test mode,
- do not grant entitlement before server-confirmed payment success.

---

## 16. High-value future features

Prioritize by user value.

### P1 — immediately valuable

- Favorites.
- Price alerts below a chosen threshold.
- "Open now" filter.
- Filter by services.
- Freshness badges.
- Cheapest / nearest / best-real-cost nearby list.
- Route detour economics.
- Brand and corrected station location.
- Clear stock-out status.

### P2 — acquisition and retention

- Search by city/postcode with dedicated shareable URLs.
- SEO pages such as `/prix-carburant/aix-en-provence/e10`.
- PWA install improvements.
- Web push alerts.
- Share a station/deal link.
- "Stations sur mon trajet": departure + destination + max detour.
- Daily/weekly local price trend.

### P3 — community quality

- Report incorrect price.
- Report rupture.
- Report wrong brand.
- Report wrong position.
- Moderation queue / reputation signals.
- Display "confirmé récemment" only when evidence supports it.

### P3 — analytics/product

- Most searched cities.
- Most selected fuels.
- station-card → navigation conversion.
- cost-calculator usage.
- ad impressions without storing unnecessary personal data.
- purchase funnel.

Do not collect precise user location server-side unless the feature needs it and privacy handling is explicit.

---

## 17. Testing requirements

### Backend

Add automated tests for:

- station bulk upsert,
- price-current upsert,
- history deduplication,
- rupture creation/update/closure,
- `/stations` bbox filtering,
- rupture filter behavior,
- station details,
- trip-cost formulas,
- entitlement/device limits,
- Stripe webhook idempotency.

### Performance tests

Create repeatable local benchmarks for:

- full import runtime,
- `/stations` query count,
- `/stations` response time with a realistic national dataset.

The map request must not regress to N+1 behavior.

### Frontend

At minimum test manually/document:

- mobile width,
- desktop,
- location allowed,
- location denied,
- no stations in viewport,
- selected fuel in rupture,
- stale price,
- premium/no-ads state,
- navigation links.

If introducing a frontend test framework is disproportionate, keep JS logic modular enough to unit test pure functions such as cost calculations.

---

## 18. Observability

Expose or record:

- last successful fuel sync,
- sync duration,
- fetched station count,
- current active ruptures,
- import errors,
- DB response timing,
- station API latency,
- current data age.

RobCore should be able to display Fuellytics health.

Add a simple health endpoint if one does not exist:

- app status,
- DB status,
- last successful sync age.

Do not expose secrets or raw database errors publicly.

---

## 19. Security and privacy

- No secrets in Git.
- Use environment variables / RobCore secret management.
- Least-privileged PostgreSQL runtime role.
- Validate all query parameters.
- Rate-limit sensitive/payment/auth endpoints.
- Transfer codes: short expiry, one-time use, hashed at rest; legacy magic links same protections.
- Hash device tokens at rest.
- Stripe webhook signature validation.
- Avoid storing user precise geolocation unless necessary.
- Do not send user geolocation to analytics by default.
- Add/adjust privacy and cookie/advertising consent UX before production advertising.

---

## 20. Implementation order

Codex should execute in this order unless the user explicitly asks otherwise.

### Milestone 0 — Measurement and safety

- [ ] Create baseline benchmark.
- [ ] Add tests around current import/API behavior.
- [ ] Document current DB schema and routes.
- [ ] Add `.env.example` for new DB settings without credentials.

Acceptance:

- existing app still runs,
- benchmark exists,
- tests capture the important current behavior.

### Milestone 1 — PostgreSQL migration

- [ ] Connect to RobCore PostgreSQL.
- [ ] Dedicated schema/role according to RobCore conventions.
- [ ] Add Alembic.
- [ ] Create normalized current-price/history/rupture schema.
- [ ] Remove production dependency on SQLite.
- [ ] Keep rollback instructions.

Acceptance:

- clean DB can be created from migrations,
- Fuellytics boots against PostgreSQL,
- no production credential is committed.

### Milestone 2 — Fast importer

- [ ] Rewrite importer with bulk upserts.
- [ ] Eliminate per-station/per-fuel SELECTs.
- [ ] Add rupture dedup/closure.
- [ ] Add sync audit.
- [ ] Add advisory lock.
- [ ] Separate importer process from FastAPI startup.
- [ ] Target 10–15 minute schedule.

Acceptance:

- full import target < 60 s,
- no duplicate rupture per sync,
- current tables reflect source after one run,
- benchmark report includes before/after.

### Milestone 3 — Fast map API

- [ ] Replace N+1 `/stations`.
- [ ] Add indexes.
- [ ] Expose availability/freshness/brand fields.
- [ ] Add detail endpoint.
- [ ] Preserve backward compatibility where reasonable.

Acceptance:

- `/stations` single/fixed-number query pattern,
- p95 local benchmark documented,
- map works using new data model.

### Milestone 4 — Brand/location enrichment

- [ ] Add enrichment tables/fields.
- [ ] Implement conservative OSM matching.
- [ ] Keep official coordinates.
- [ ] Use high-confidence display position.
- [ ] Add enrichment diagnostics.

Acceptance:

- unmatched stations remain usable,
- low-confidence match never silently replaces official location,
- brand/location source is auditable.

### Milestone 5 — UX redesign

- [ ] New markers.
- [ ] rupture marker state.
- [ ] zoom 6–7 region aggregate layer using existing recap data.
- [ ] zoom 8–10 department aggregate layer using existing recap data.
- [ ] zoom >= 11 station bbox requests only.
- [ ] mobile bottom sheet.
- [ ] last-update/freshness display.
- [ ] brand display.
- [ ] simplify history chart in main station card.

Acceptance:

- mobile-first map is usable with one hand,
- selected marker/state remains obvious,
- rupture is impossible to confuse with available fuel.

### Milestone 6 — True trip cost + navigation

- [ ] vehicle consumption setting.
- [ ] liters-to-buy input.
- [ ] route provider abstraction.
- [ ] trip cost.
- [ ] detour cost.
- [ ] net saving.
- [ ] break-even liters.
- [ ] `Y aller`.
- [ ] best-real-cost nearby ranking.

Acceptance:

- formulas covered by tests,
- route API failure falls back gracefully,
- navigation still works without paid account.

### Milestone 7 — Ads + €2 ad-free

- [ ] consent/privacy layer appropriate to ad provider.
- [ ] banner at the bottom of the splash/loading screen without blocking app readiness.
- [ ] banner at the bottom of opened station details.
- [ ] Stripe Checkout.
- [ ] webhook.
- [ ] admin-reviewed support ticket and one-use transfer code.
- [ ] max 1 active browser/device profile per new purchase; grandfather existing purchases.
- [ ] hide all ads for entitled user.

Acceptance:

- no entitlement can be forged from frontend state alone,
- payment webhook is idempotent,
- ad-free bound to one browser/device profile per new purchase; verified support can move it,
- free UX remains pleasant.

### Milestone 8 — Growth features

Implement only after core metrics are healthy.

- [ ] favorites,
- [ ] alerts,
- [ ] route search,
- [ ] city/SEO pages,
- [ ] user corrections,
- [ ] richer analytics.

---

## 21. Codex working rules

When Codex works on this repository:

1. Inspect the current code before editing.
2. Inspect RobCore local infrastructure before deciding PostgreSQL connection conventions.
3. Never invent RobCore passwords, ports, container names, or secrets.
4. Prefer small coherent commits.
5. Run relevant tests after each phase.
6. Do not rewrite unrelated admin/overview code while optimizing map/import code.
7. Preserve API compatibility where cheap; document deliberate breaking changes.
8. Use Alembic for DB structure changes.
9. Do not use `verify=False` for production HTTP requests.
10. Add timeouts to outbound HTTP requests.
11. Add retries with bounded exponential backoff only where idempotent.
12. Never recursively call the importer as retry logic.
13. Do not hide exceptions that should make a sync run fail.
14. Keep upstream data ingestion separate from optional OSM enrichment.
15. Measure before and after performance work.
16. Do not add Redis unless PostgreSQL/query optimization is insufficient or there is a clear queue/cache use case.
17. Prefer server-calculated availability and comparison status over duplicating business logic in JavaScript.
18. Keep trip-cost calculation logic shared/testable.
19. Do not implement intrusive advertising patterns.
20. Before completing a milestone, update documentation with configuration and deployment changes.

---

## 22. First Codex task

Start with Milestones 0–2 only.

Expected first work package:

1. Audit current SQL query patterns and importer.
2. Add a reproducible benchmark.
3. Inspect local RobCore PostgreSQL deployment/configuration.
4. Propose the exact PostgreSQL connection/schema migration plan in a short implementation note.
5. Add Alembic and PostgreSQL configuration.
6. Create the new DB schema.
7. Rewrite `fetch_data.py` into a bulk importer.
8. Implement correct rupture lifecycle.
9. Add `sync_run`.
10. Move recurring sync out of FastAPI startup/process.
11. Run benchmark and tests.
12. Report:
    - old import duration,
    - new import duration,
    - SQL-query-count reduction if measured,
    - rows imported,
    - any source-data anomalies discovered.

Do NOT start ads, payment, routing, or the visual redesign until the data path is fast and reliable.

---

## 23. Product north-star

Fuellytics should answer a better question than:

> "Where is fuel cheapest?"

It should answer:

> "Where should I actually go right now, given price, availability, distance, detour cost, and my car?"

Every major product decision should support that goal.


## RobCorp product quality gates
Before a UI or SEO delivery, use [docs/product-quality-gates.md](docs/product-quality-gates.md) as the acceptance checklist and report measured results, remaining verification and justified non-applicable items. Do not equate development tests with production Core Web Vitals or search-engine indexation.
