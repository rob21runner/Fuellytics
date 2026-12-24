# Milestone 3 — station API and reads during refresh

## Validation results — 25 October 2026

Anaconda Fuellytics, existing RobCore clean VM PostgreSQL 17, national dataset
of 9,812 stations / 58,872 current fuel rows. The saved reference snapshot had
30,508 priced fuel records; the final freshly downloaded feed had 30,449.
Measured with a real loopback HTTP server and SSH to the VM; no response cache.
The three sampled viewports cover Paris, Aix-en-Provence and Lyon. These are
local development measurements, not a production load/capacity guarantee.

| Endpoint | Before import, p95 | During national import, p95 | During import, maximum |
| --- | ---: | ---: | ---: |
| Map | 158.01 ms (30 requests) | 127.36 ms (70 requests) | 166.27 ms |
| Station detail | 192.95 ms (30 requests) | 174.74 ms (70 requests) | 196.54 ms |
| Health | — | 307.79 ms (69 requests) | 337.03 ms |

**209 HTTP reads during the live importer process: zero errors/timeouts and no empty
map results in the sampled occupied viewports.** All 101 measured map requests
(including before/after checks) used one application SELECT. Database connection
pool liveness checks are additional fixed overhead, not per-station queries.
The fresh national import succeeded with zero malformed records and seven
genuinely changed price observations inserted. The worker reported 28,848 ms of
database work and 985 ms downloading the source. Before
and during results should be read as sample variation, not as evidence that
importing makes reads faster.

An earlier unchanged-snapshot concurrency run also completed 215 reads during
the worker with zero errors and zero price-history inserts; its raw output is
retained in `benchmarks/api-snapshot-concurrency.json`. The final run uses the
live source (`benchmarks/api-live-concurrency.json`), leaving current data at the
latest official snapshot rather than restoring the older saved fixture.

The completed six-request legacy baseline used **29, 93 or 149 application
SELECTs per map request**, depending on viewport; its map p50 was 5,784.29 ms
and p95 was 9,449.58 ms on this small sample. The old compatible
history endpoint had a 293.01 ms p95 over six requests; it is not the same payload
as the new station detail endpoint. Default availability filtering also means
the new map excludes ruptured/discontinued fuels that the old map included.

An initial 30-request legacy map run with a five-second HTTP deadline had **20
timeouts**; only the ten successes have latency statistics in
`benchmarks/api-baseline-timeouts.json`. Those successful-only percentiles must
not be presented as the full legacy p95. Query deltas in that timeout run can
overlap still-running legacy handlers, so use the separate completed-request
baseline for query counts.

The reference PostgreSQL query plan uses `ix_station_bbox` and
`station_fuel_current_pkey`; the sampled map query executed in **1.643 ms** in
PostgreSQL (warm DB buffers, excluding HTTP/SSH time). Existing indexes are
adequate for these measured requests; no extra migration/index was added.
Raw timings/plans are retained in `benchmarks/api-*.json` and
`benchmarks/map-query-plan-snapshot.json` (the live run also saves its own plan).

**29 PostgreSQL tests passed**, including two controlled concurrency tests that
change identity and prices, hold the completed writes uncommitted, and verify
read access before commit and after commit/rollback. The corresponding local
SQLite suite has 26 passes and three PostgreSQL-specific skips. The unchanged
national replay verifies read availability under realistic work; the controlled
tests separately prove publication of changed values and rollback isolation.

## API compatibility and validation

Both `/stations` and `/stations/` now respond directly, without a redirect.
The existing `x_min`, `y_min`, `x_max`, `y_max`, `fuel` parameters and array
response remain. `latitude`, `longitude`, `prix` are retained for the current
frontend; `lat`, `lon`, `price`, `fuel`, `brand`, location confidence,
availability, rupture start/type and per-fuel timestamps are added.

Only `GAZOLE`, `SP95`, `E85`, `GPLC`, `E10`, `SP98` are accepted, case-insensitively.
Coordinates must be finite, within geographic ranges and strictly increasing.
Each bounding-box span is limited to six degrees: country-wide station requests
are rejected with 422. The current frontend already fetches stations only from
zoom 11. Lower-zoom aggregate UX remains a later milestone.

The default result limit is 1,000, maximum 2,000. `X-Results-Truncated: true`
means the caller should zoom in or narrow the bbox. Results have stable ID order.
`hide_ruptures=true` is the default: unavailable fuels are excluded. Explicit
`hide_ruptures=false` includes temporary ruptures, even with no price; definitively
non-distributed fuels remain excluded. Explicit rupture results can therefore
have null `price`/`prix`. The current frontend uses the default available-only
response, so its numeric price marker contract remains valid.

This deliberately changes the old behavior that could present historical prices
as still available. The availability switch and marker redesign are deferred;
the existing client benefits immediately from available-only map results.

## Detail and history

`GET /stations/{id}` returns address, brand, display/original coordinates,
services, opening hours, all six current fuel states and up to 12 historical
observations **per fuel**. Unknown IDs return 404. Missing price observations do
not hide an existing station. Historical entries retain their upstream timestamp.

`GET /stations/{id}/history` keeps the original `station`/`history` structure,
French fuel display labels and missing-ID `{error: ...}` behavior. Its history
remains available for existing charts. `prix_actuels` now comes from available
current fuels, not the latest historical observation of a discontinued fuel.
`station.availability` adds the full current state. Older historical observations
remain available even for ruptured fuels, clearly separated from current prices.

`data_stale` compares the last source observation to `SYNC_STALE_SECONDS`
(default 1,800). `price_stale` compares the actual upstream price timestamp to
`PRICE_STALE_SECONDS` (default seven days). `freshness=stale` means either is old.
An old price can still be the latest official price; availability and freshness
are separate fields. No stale timestamp is refreshed just by serving a request.

## Query pattern, indexes and visibility

Map requests use **one SELECT**, joining `stations` and `station_fuel_current`.
The existing Alembic indexes cover display bounding boxes, station/fuel lookup,
fuel/availability and station/fuel history order. No new DDL is needed here;
Alembic revisions 0001/0002 remain current.

Detail and compatible history also each use **one SELECT**. A window-ranked
history subquery and joins give identity, fuel availability and history within
the same PostgreSQL statement snapshot. The history limit for the new detail
endpoint is applied per fuel before response construction.

The importer writes all station, fuel and history changes in one transaction.
PostgreSQL's ordinary MVCC reads continue to see committed data while those
writes are in progress. No tables are truncated, swapped or locked for reads;
the import advisory lock coordinates workers only. A request sees the previous
committed version until publication, then subsequent requests see the committed
new version. Separate HTTP requests may straddle that commit; no session-wide
snapshot is promised. A failed import leaves the last committed data visible.

Map/detail responses allow a short `Cache-Control: public, max-age=15` cache.
Thus browsers/proxies may display the previous committed response for up to 15
seconds after a successful sync. Server benchmarks bypass response caching.
Map `Server-Timing` exposes database and handler milliseconds; logs record fuel,
row count, truncation and timing without recording the caller's coordinates.

## Reproduction (Anaconda Fuellytics)

```powershell
conda activate Fuellytics
$env:TEST_POSTGRES='1'
python scripts/robcore-db.py --role owner run -- python -m pytest tests -q -p no:cacheprovider --basetemp=.private/pytest-m3
Remove-Item Env:TEST_POSTGRES
python scripts/robcore-db.py run -- python benchmarks/api.py --legacy --timeout 30 --iterations 6 --output benchmarks/api-baseline.json
python scripts/robcore-db.py run -- python benchmarks/api.py --during-sync --output benchmarks/api-current.json
```

The concurrency benchmark downloads a fresh official feed by default, using the
same importer as a normal update. `--source benchmarks/national.geojson` permits
an explicit saved-snapshot replay for an isolated test database. Do not replay
an older snapshot over a live database: it may replace newer upstream data.
See the Milestones 0–2 [reproduction instructions](data-path.md) to capture one.
Run this benchmark against the intended development environment, not as an
automatic production startup check. It opens a real loopback HTTP server with FastAPI and
Uvicorn while an independent Python importer process uses its own connections.
Optional lifecycle webhooks are not invoked.

The HTTP concurrency benchmark explicitly passes `--skip-recap` to isolate fuel
ingestion timing. Normal CLI refreshes publish recap automatically; use
`fetch_data.py --recap-only` to repair previously stale recap files. A May 2025
recap left by the old version was regenerated and verified over all six live
`/recap` fuel responses on 25 October 2026.

The PostgreSQL regression suite additionally holds a changed snapshot uncommitted
after all writes, reads map/detail/history through separate connections, and
asserts that all return the original values without waiting for the writer.
It then verifies both publication after commit and preservation after rollback.
Tests use temporary isolated schemas; synthetic price changes never reach the
national app tables.
