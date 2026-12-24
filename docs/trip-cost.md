# Trip cost and nearby comparison

> Current implementation: [device-side IGN routing and five-station selection](routing-ign.md).
> The browser computes the real comparison. The POST endpoint below is retained
> as a legacy aerial estimate, without server-side routing calls.

The station card's **Coût réel** button opens the calculator on demand. It keeps
the compact station layout until opened. Consumption (L/100 km), liters to buy,
fuel and radius are local browser preferences, without an account. A departure
can be the explicitly requested GPS position or the center of the map. The
navigation chooser supports Google Maps, Waze and Apple Plans.

## Calculation and comparison basis

Distances and durations are **round trip**. For every compared station:

- Trip liters = round-trip km / 100 × consumption.
- Trip cost = trip liters × reference fuel price.
- Pump saving = liters to buy × (reference price − station price).
- Extra distance = max(0, target round-trip km − reference round-trip km).
- Detour cost = extra distance / 100 × consumption × reference price.
- Net saving = pump saving − detour cost.
- Break-even liters = detour cost / positive price difference; otherwise absent.
- Total = fuel bought + fuel consumed for the round trip, excluding tolls, wear
  and the value of travel time.

The reference is the shortest round trip among compared stations. Money uses
decimal arithmetic, rounded only for display/API monetary results. Negative
savings are shown as an additional cost. Prices and stock state come from the
government current-price table, never from routing or a client-supplied price.

## Bounded search

`POST /trips/compare` accepts finite coordinates, a supported fuel, consumption
in (0,50], liters in (0,200], radius 1–30 km and a selected station ID. The
response is not cacheable and contains no departure coordinates. The API has a
per-process/IP limit of 12 comparisons/minute; its bounded counters are only
in memory. No account, analytics event or database write is involved.

The server fetches up to 300 nearest viewport/radius candidates using one
indexed bounding-box join to current prices; the selected station may require
one extra query. A great-circle filter restricts the actual radius. Ruptures,
non-distributed fuels, missing/invalid prices and prices older than the configured
price-age threshold are excluded. An old availability observation remains
usable as last-known data, with one explicit note.

At most five candidates are compared: selected, nearest, lowest pump price
and promising total-cost candidates. The response/UI reports how
many were compared and how many were found. Road-mode results therefore rank
the shortlist, not an exhaustive route computation for all surrounding stations.
Dense searches show their truncation; only shortlist data reaches the browser.

## Routing configuration

IGN is called directly from the browser on explicit calculation. No routing
environment variable, secret or local OSRM graph is needed. Up to five routes
use departure → station → departure, with a five-minute device-memory cache.
Route starts are spaced by 350 ms, with at most two in flight.

Only valid road routes enter road rankings. If all routes fail, results clearly
say **Estimation à vol d’oiseau**, use twice the straight-line distance and omit
duration. See [routing, privacy, provider failure and validation](routing-ign.md)
for the full algorithm and current live-service status.

## Local use and validation

No DB migration or extra dependency is required. Use Anaconda Fuellytics and
the running RobCore PostgreSQL VM; restart the web process to load the new routes.

```powershell
python -m pytest tests/test_trips.py -q
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py --script scripts/verify_trip_ui.cjs
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py --script scripts/verify_map_ui.cjs
```

Tests cover formulas and break-even, authoritative DB prices, query count,
rupture/stale-price exclusion, finite/bounded parameters, route unit conversion,
return leg, consent, cache, routing-failure fallback and rate limiting. Browser
QA uses actual PostgreSQL prices with simulated allowed/denied geolocation,
map-center fallback, local preferences, navigation links and no precise-location
analytics. Its report is `benchmarks/trip-ui.json`; screenshots are under
`.private/trip-results-*.png`.
