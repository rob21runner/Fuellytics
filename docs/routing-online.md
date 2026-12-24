# Current browser-side routing

The local map defaults to **OSRM/FOSSGIS** following verified IGN routing
failures on 2026-10-26. There is no routing provider selector in the user interface;
OSRM is used automatically. The IGN adapter is retained internally. The button is simply
"Comparer" before and after calculations, including failures. There is no automatic
switch that sends a departure to another provider.

RobCore serves station prices from PostgreSQL. Routes are requested directly
from the browser only after the explicit comparison button. Opening the map,
a station or the calculator makes no routing call. No new key, dependency,
national download, server routing call or VM service is needed.

## IGN diagnosis

Capability discovery returns HTTP 200, but the documented `/navigation/itineraire`
returns 404 with `{"error":"Not found"}`, including for the official Paris example.
The advertised `/navigation/route`, trailing-slash variant and
`/navigation/itineraire/route` also failed. Isochrone calculation worked in the
latest independent test. A public-path mapping issue is a hypothesis; the
internal cause and recovery time cannot be established from public responses.

`scripts/diagnose_ign.py` reproduces the check with public Paris coordinates,
without a user's GPS. `--probe-advertised-paths` also checks the alternatives.
It records `benchmarks/ign-availability.json` and exits 1 on unavailable routing.
The IGN adapter remains available for explicit retry after upstream recovery.

## OSRM behavior and limits

The existing intelligent shortlist still selects up to five distinct stations:
selected, closest, cheapest, then price/distance frontier candidates. Ruptures,
fuels not sold and unusable prices are excluded. Only a bounded viewport is fetched.

Routing is now adaptive: schedule-closed stations are excluded, and remaining
candidates dominated by accepted road results are skipped without filling five
calls. Known-open alternatives are preserved when other hours are unknown.
After routing, dominated recommendations are removed using measured distances.
The cheapest closed station remains visible separately when it has the lowest
pump price overall, with a straight-line distance and no routing call.
See [the algorithm, opening semantics and before/after benchmark](routing-pruning.md).

The calculator accepts old prices and, for the selected station, its last-known
historical price when the current observation is missing. Such amounts are
explicitly labelled estimates, with the date and a warning that the pump price
may have changed. It preserves original availability and never resurrects a
ruptured/non-distributed fuel. If no usable price exists, it compares eligible
neighbors without the selected station. PostgreSQL current data stay unchanged.

The single "Y aller" action opens Google Maps, Waze and Apple Plans links directly.
There is no separate arrow control. Escape closes the chooser and keeps the
station panel open. No account or routing calculation is required for navigation.

Technical paragraphs and service credits were removed from the bottom of the
results. The map attribution links the routing sources and map correction page;
`/about#routing` contains provider privacy, cache and calculation explanations.
The form keeps only a short departure-sharing notice and privacy link. Price-age
warnings, failure explanations and the useful financial results remain visible.
The close button has no circular background in either light or dark mode.

Each request to `routing.openstreetmap.de/routed-car/route/v1/driving` contains
departure → station → departure. Actual return legs determine distance/time;
one outbound distance is never simply doubled. Responses must have `code=Ok`,
two legs, finite meter/second totals and GeoJSON covering all requested points
within 300 m. Existing tested net-saving and break-even formulas are reused.

OSRM calls are serial and start at least 1.1 seconds apart. A Web Lock and local
timestamp coordinate tabs without storing GPS. Requests use the browser's user
agent, origin-only referrer and omitted credentials. This follows the service's
one-request-per-second policy for this local/light use. Shared IPs can still
hit limits. No scraping or background route prefetch occurs.

The calculator discloses the provider receiving the departure and station
coordinates, notes provider-side request logging and links its privacy page
before submission. Results attribute OSRM/FOSSGIS and OpenStreetMap, link OSM
copyright and offer a map correction link. Public service access is not a
production SLA: arrange suitable capacity before heavy/public deployment.

Quota cooldowns and five-minute in-memory route caches are provider-specific.
The cache holds at most 64 entries; no coordinates are persisted or sent to
analytics. Changing liters/consumption reuses cached routes. Each request has an
eight-second timeout and each comparison a twenty-second budget. A 429 respects
Retry-After with at most one bounded retry. Service-wide failures stop queued
work; failed stations are excluded from road rankings. Total failure is labelled
as an aerial estimate, with no invented driving duration. Cancellation aborts HTTP.

## Configuration and verification

`GET /trips/config` reports default `provider=osrm`,
`host=routing.openstreetmap.de`, `providers=[osrm,ign]`, `client_side=true`,
`self_hosted=false`, `max_stations=5`. Existing field names remain. Legacy
POST `/trips/compare` stays an aerial estimate with no external calls. If a CSP
is added, allow both HTTPS provider origins in `connect-src`.

`tests/trip-routing.test.cjs`: 17 passing cases cover formulas, shortlisting,
provider isolation, pacing, cache reuse, cancellation, failures and validation.
`scripts/verify_trip_ui.cjs` checks automatic OSRM use without a provider selector
on desktop/mobile, with simulated OSRM responses and real PostgreSQL prices.

`scripts/verify_osrm_live.cjs` obtained five **unmocked** browser route responses
using a synthetic public departure. `benchmarks/osrm-live.json` records five
HTTP 200s, 1,099 ms minimum observed spacing, cached recalculation, no browser
errors and all five cards reachable on mobile. This verifies the relief service;
it does not claim that IGN itself was repaired.

Sources: [IGN routing documentation](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/calcul-itineraire/),
[live IGN capabilities](https://data.geopf.fr/navigation/getcapabilities),
[FOSSGIS policy and privacy](https://routing.openstreetmap.de/about.html).
