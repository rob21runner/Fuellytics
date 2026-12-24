# IGN routing from the user's device

**Current local default (2026-10-26): OSRM/FOSSGIS relief service.** IGN remains
selectable, but its documented route path still returns 404. See
[current routing setup and live verification](routing-online.md). The details
below describe the IGN option and its earlier verification.

When IGN is selected, Fuellytics uses its API directly from the browser after the
user presses **Comparer avec l’IGN**. RobCore serves current station prices from
PostgreSQL; it neither calls IGN nor calculates the new comparison. There is no
routing API key, national download, routing worker or server routing tunnel.

## Selecting five stations

The browser requests the chosen fuel in a bounded viewport through `/stations`,
with `include_address=true` for comparison labels. This remains one SQL query;
ordinary map requests keep their existing payload. The departure is never posted
to `/trips/compare`. The server sees a map bounding box, as for normal map usage.

Client-side great-circle filtering removes stations outside the chosen radius,
ruptures, fuels not sold, invalid/missing prices and prices older than seven days.
At most five distinct station IDs are retained, always including:

1. The station currently opened by the user.
2. The closest station by straight-line distance.
3. The cheapest pump price in the eligible sector.
4. Remaining candidates from the price/distance Pareto frontier, ordered by
   estimated total cost for the selected liters and consumption.
5. Further best estimated candidates if needed to fill five slots.

Overlapping choices are deduplicated; the shortlist is filled to five when five
eligible stations exist. Otherwise all eligible stations are compared. The
estimate uses 2 × 1.3 × straight-line km solely for shortlisting. It is replaced
by IGN's actual return-trip distance for the road ranking. The UI explains that
the ranking covers the shortlist; it does not certify the best of every station
in the radius. Dense responses are capped at 2,000 stations and visibly flagged.

## Direct IGN requests and privacy

The API's capabilities are discovered on the device and reused for an hour.
`bdtopo-osrm` is preferred; `bdtopo-valhalla` is used when it is the available
official resource. Each of the five stations requires at most one route request:
departure → station → departure, with the station as an intermediate point.
Return legs are therefore not a doubled one-way distance.

Requests use HTTPS, CORS, omitted credentials, no referrer and `cache: no-store`.
An on-screen explanation tells the user that IGN receives the departure and up
to five station positions. No IGN request occurs merely by opening a card or
calculator. Distances, times and departures are never written to the database,
analytics or browser persistent storage. If a deployment sets a CSP, its
`connect-src` must permit `https://data.geopf.fr` in addition to existing map hosts.

Only route distance/time pairs are cached for five minutes in device memory,
with a maximum of 64 entries. Changing liters or consumption reuses cached routes;
changed shortlist members alone need new calls. Expiry removes the coordinate
cache keys. A local-storage timestamp, containing no coordinates, coordinates
request pacing between tabs via Web Locks where supported.

Starts are spaced by at least 350 ms and at most two route calls are in flight.
Each request has an eight-second timeout. An HTTP 429 gets at most one bounded
retry respecting a short Retry-After. This stays below IGN's documented five
requests/second/IP in ordinary use; shared IPs can still reach provider limits.
The whole calculation has a twenty-second budget. A failed comparison reports
a distinct cause: missing API path, absent resource, quota, timeout, network,
invalid response/geometry or an unreachable station. The exact unmatched-path
404 and service-wide 502/503/504 stop queued calls for the rest of that batch;
already cached or in-flight successful routes remain usable. A structured
`No path found` is station-specific and does not stop the other four routes.
After a missing-path error, an explicit retry refreshes the capability list.

Distances are requested in meters and times in seconds. Responses must contain
two portions, valid nonnegative numbers and a round-trip geometry with start,
station and return within 300 m of their requested positions. A zero-length
route to a distinct station is rejected.

## Cost calculation and failures

The closest valid road return trip becomes the reference. All five calculations
then run on the device: trip cost, additional distance, detour cost, pump saving,
net saving and break-even liters. Decimal rational arithmetic uses HALF_UP
rounding, checked against shared Python Decimal fixtures, including negative
half cents. Vehicle preferences remain local; the UI clearly labels A/R costs
and excludes tolls.

Failed routes are omitted from road rankings, retaining valid routes for other
stations. A failed selected station shows no invented road cost. If every route
fails, the comparison is explicitly labeled **Estimation à vol d’oiseau**, with
no driving duration. There is no silent fallback to another provider.

`/trips/config` now reports `provider=osrm`, `providers=[osrm,ign]`,
`client_side=true`, `max_stations=5`. The legacy POST `/trips/compare` remains an aerial estimate
only; old OSRM environment settings cannot trigger server routing calls.

## Validation

```powershell
python -m pytest -q
node --test tests/map-utils.test.cjs tests/trip-routing.test.cjs
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py --script scripts/verify_trip_ui.cjs
node scripts/verify_ign_live.cjs http://127.0.0.1:8010
```

`benchmarks/trip-ui.json` records desktop/mobile browser QA against real
PostgreSQL prices with mocked IGN responses: five distinct direct calls,
no server comparison POST, paced calls, reused cache, denied GPS/map-center
alternative, navigation links and explicit provider failure.

`benchmarks/ign-live.json` is a separate, unmocked browser check using current
PostgreSQL prices and a synthetic public-city departure. On **2026-10-26**, capability discovery returned
HTTP 200, but the documented `/navigation/itineraire` returned **HTTP 404**.
The browser correctly displayed aerial fallback. Real road-service availability
is therefore not claimed from the mocked UI tests; rerun the live check when
the upstream service is available.

Further diagnosis is recorded in `benchmarks/ign-diagnostic.json`. On the official
Paris example, both routing resources returned `{"error":"Not found"}`. This
matches Road2's unmatched-HTTP-path handler, whereas the isochrone endpoint
returned a different, structured computation error. A public URL mapping/config
mismatch or API change is a hypothesis; a temporary outage and its recovery
have not been established. Do not promise that waiting alone will fix it.

The updated five-station live check records the complete shortlist, the precise
failure code and actual IGN HTTP calls. Node tests cover missing-path and 503
circuit behavior, explicit retry/recovery, preserved valid routes, network
diagnosis, expired batch deadlines and cancellation during an in-flight request.

Sources: [IGN routing documentation](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/calcul-itineraire/),
[live capabilities](https://data.geopf.fr/navigation/getcapabilities),
[IGN service terms](https://cartes.gouv.fr/cgu/).
