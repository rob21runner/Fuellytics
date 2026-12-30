# Milestone 5 — mobile map and aggregate zoom layers

The map page now uses compact rectangular price signs with text brands, explicit rupture
states, freshness indicators and a selected outline. Prices retain three decimal
places. The station view is a desktop drawer on the right and a mobile bottom sheet, with
an accessible close button, expand/collapse handle and scrollable useful content.

## Network and data rules

| Map zoom | Display | Requests |
| --- | --- | --- |
| 6–7 | Region polygons, average-price labels/tooltips | `/map/zones?zone_type=region&fuel=…` + cached `regions.geojson` |
| 8–10 | Department polygons, average-price labels/tooltips | `/map/zones?zone_type=departement&fuel=…` + cached `departements.geojson` |
| 11–13 | Viewport station clusters; isolated stations remain individual | `/stations` with a 20% padded bbox, selected fuel and rupture filter |
| 14+ | Individual station signs | Same bounded station endpoint |

No individual station download occurs below zoom 11. A small screen-space grid
groups only the currently visible stations at zooms 11–13, without an additional
clustering dependency. Group cards show count, minimum pump price and a color
distribution (green/blue/red/grey); old prices retain a clock indicator. Clicking
a group zooms to at least 14. Clicking a region zooms to 8; a department to 11.
Geometry is loaded once per level and reused across fuel changes. Aggregate
payloads contain current average/minimum/median, available-station count and
old-price count, with a source observation timestamp. They do not contain
station lists. Responses are cacheable for 30 seconds; static boundaries retain
their normal browser cache/ETag behavior. Gzip compresses larger responses.

The new aggregate endpoint reuses the existing recap job/files. `map_zones`
keeps current region and department statistics separate, including cases whose
names coincide. Legacy `/recap`, `/recap/price`, overview and admin routes remain
compatible. The cache uses file modification/version information; files are
still published atomically. Missing/invalid aggregate files return 503 rather
than downloading the national station list during an HTTP request.

Station colors are calculated by the server against the **department median**
for that fuel, with a neutral band of ±3 c€/L. They do not depend on viewport
minimum/maximum. Fewer than three reference stations, stale prices, or a
recap watermark older than the returned source observation produce a neutral
comparison. This prevents a newly committed price being colored using an
aggregate that has not yet been rebuilt. Polygons compare their average with
the national median for the selected fuel. Stale source observations and prices
older than seven days are distinguished; a recent recap rebuild cannot make
old source observations appear fresh. An old availability observation retains
the clock/warning without erasing the comparison of a still-recent price against
its committed department snapshot. Freshness and price level are independent.

`/stations` remains **one application SELECT**. The comparison reference is
read from the cached recap, with no per-station SQL. `/map/zones` performs no
SQL at request time. A normal CLI import rebuilds recap after its committed
fuel transaction, so references become available on publication. No new DB
schema migration is required for this milestone.

## Interaction and station details

The default checked **Masquer les ruptures** option omits unavailable fuels.
Turning it off displays temporary ruptures with a grey pin and explicit
“Rupture” text; definitive/non-distributed fuels are never offered as valid map
results. Missing prices remain absent, rather than displaying zero. Old data
has a clock indicator. Availability observation age and price modification age
remain distinct: a Friday price is not old on Sunday. The default price-age
threshold remains seven days; weekends do not manufacture source updates.
An import delayed beyond 30 minutes keeps its technical stale status for health
monitoring, but the station card shows the last availability observation date
only once. Its hero reads “Disponible au dernier relevé” when applicable.
Ordinary available fuel rows have no repeated availability/warning text.
Ruptures and non-distribution stay explicit per fuel. “Prix ancien” is reserved
for a selected price actually beyond the price-age threshold; rows retain dates.

Existing Leaflet marker objects are updated by ID. Identical visual states keep
the same icon DOM; price/status/brand changes update only the relevant icons,
and changed positions use `setLatLng`. Cache size is bounded at 2,500 markers;
viewport cache age is at most 60 seconds. Crossing below zoom 11 immediately
hides station markers. Abort controllers and request versions reject late
responses, including an old fuel response arriving after the user switches fuel.
Errors preserve the last known data. A map movement or the automatic refresh
retries the request; there is no manual reload button. An empty
viewport is explicitly explained. Dense/truncated results ask the user to zoom.

The selected station uses `/stations/{id}` and shows brand, address, selected
price/availability, upstream update time, rupture start, other fuels and their
individual freshness. The selection stays outlined without a scale animation;
the map pans when needed to keep it clear of the mobile sheet. Escape/close
returns focus to the selected marker. The sheet handle supports tap, keyboard
activation and vertical dragging. If a refresh changes the selected fuel's
state, its open card is refreshed too, preserving the user's scroll/sections.

The drawer now has a fixed close/handle bar, scrollable content and a persistent
navigation footer. The brand/logo and address lead the card; selected fuel price
is emphasized, then the distributed fuels appear as two-column selectable
cards. Selecting a fuel updates the main map's fuel preference while retaining
the station card. Non-distributed historical fuels remain disabled. Opening
information/services precede the history; a 24/24 note is visible without having
to expand the service list. Rupture and stale-observation semantics are unchanged.

On desktop, the compact 360 px drawer occupies the right edge and grows only
as needed, up to the viewport height. At narrower desktop/tablet sizes it sits below the toolbar.
On mobile it remains a bottom sheet, with a 44 px close/drag target, expand/collapse
handle and safe-area-aware navigation footer. The map keeps the selected marker
clear of the drawer. Starting another station request immediately removes the
previous station's navigation link until the new detail is ready.

Zoom buttons and the price legend have permanent positions below the left
toolbar; opening/closing/expanding a station never moves or hides them. The
legend only shows the three color classes, with no comparison-reference subtitle.
Price history is initially collapsed. The city/postcode field has a compact
160 px desktop track (at most 240 px on mobile), a shorter placeholder, and a
flex-centered SVG search arrow. Its height is 46 px on desktop and 44 px on
mobile, matching the neighboring controls. The selected fuel appears only in
the main price block; “Autres carburants” lists the other offered fuels and is
omitted when empty. A sole other fuel uses a compact full-width row. Changing
fuel updates both the main price and the list, without leaving a duplicate.
QA compares map-control rectangles before and
after opening the drawer and checks arrow centering in both axes.

“Y aller” opens Google Maps driving navigation without an account. It is
disabled for a currently unavailable selected fuel. The address/display
coordinates are sent to Google only after the user follows that link.
Only distributed fuels or fuels with real historical observations appear in the
fuel list. Temporary ruptures stay visible; fuels never sold there are omitted.
Services have labeled icons; 24/24 automates show a single 24h/24 · 7j/7 note
without a redundant daily schedule.

The main history is a small SVG chart, with no Plotly download on the map
page. Full selected-fuel history is fetched only when the user opens the detail
section. Charts include explicit euro-per-liter and date axes, observation dots,
price range, dates and a pointer/touch readout;
a single observation is centered and explicitly identified instead of drawing
a fictitious variation. Time spacing follows source dates when available.
Services/opening information is collapsed by default. Source strings
are rendered as text/escaped markup, including OSM names and services.

The V1 branded splash logo fades and zooms in over 1.2 seconds. It starts to fade out after two seconds, independent of map/GPS/statistics/advertising or the window load event; it is dismissed by 2.8 seconds and CSS independently hides it if JavaScript fails. Pointer, keyboard navigation or Escape may dismiss it sooner, and reduced motion skips it. The intro never displays ads. The app requests geolocation immediately on opening. The browser prompts
when permission is undecided, and acceptance centers the map at zoom 13 with a
blue position dot. A previously granted permission centers automatically; a
previously blocked permission remains governed by the browser. Refusal or a
missing geolocation API leaves the map usable in its initial view. Permission
inspection is optional, so browsers without it still request location. A late
GPS result cannot override a newer manual map movement; an explicit “Autour de
moi” click takes priority. Allowed/denied flows are handled and no precise
location is sent to analytics. City/postcode
search remains a bounded, explicit browser search, with a timeout.

The header restores the original arrangement: application logo, styled fuel
dropdown, city search and geolocation on the left; page navigation centered
independently on desktop. Narrow screens stack the two surfaces. The supplied
`fuellytics_name.svg` is the application logo. Station panels have an opaque
background so underlying markers cannot bleed into the charts. Shell, Carrefour
and Auchan use local Simple Icons CC0 assets; additional brand logos use audited
Wikimedia Commons assets. Source, license and checksums are recorded in
`static/img/brands/sources.json`. Unknown brands retain their name. Price signs
and polygons use green, blue and red.

The fuel dropdown uses the map palette, radii and focus styles, with selected
option checkmark, listbox/combobox semantics, arrow/Home/End/type-ahead keyboard
navigation, Escape and outside-click dismissal. The native select stays hidden
as a compatibility bridge for its values and change event. Routine loading and
station counts no longer create a box below the controls; only actionable
errors, empty viewports and truncated-result warnings appear there.

Each individual marker has a visible ground point centered exactly on its
Leaflet coordinate, joined to the price card by a small stem. Its fixed 108×70
geometry is shared with the icon anchor (54,70). Browser QA compares the dot's
screen center with the projected station coordinate, within 1.5 pixels. This
avoids confusing the raised price card with the station position. It does not
invent corrected geographical coordinates. `benchmarks/map-position-audit.json`
checks the 6,862 OSM positions against the imported OSM extract; no mismatch or
displacement beyond the allowed 100 m was found. Stations still using official
coordinates can remain imprecise; individual ground-truth corrections require
a specific station and independent evidence.

`scripts/verify_map_alignment.cjs` checks the running localhost:8010 map with
real OSM France tiles at zoom 18. It checks tile origins against Web Mercator
projection, the station ground point against the projected coordinate and logo
dimensions; its screenshot and report are `.private/map-alignment-real.png` and
`benchmarks/map-alignment-real.json`. This is a small visual check, not a bulk
tile download. The reference station was also checked against the current OSM
node 6831244256; its coordinates match the imported display position exactly.

## Local startup and cache rebuild

Use the existing Anaconda Fuellytics environment and running RobCore VM:

```powershell
conda activate Fuellytics
python scripts/robcore-db.py run -- python fetch_data.py --recap-only
python scripts/robcore-db.py run -- python -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Restart an existing Uvicorn process to load the new `/map/zones` route and API
comparison fields, then refresh the browser (Ctrl+F5). The page loads versioned
map CSS/helpers/JavaScript. The new CSS is scoped to `map-page`, leaving the
overview/admin styles intact. The production worker command is unchanged:
normal fuel sync already republishes the recap files. Timers are still managed
separately from the HTTP process.

## Verification

The full PostgreSQL suite passed **60 tests**; the new aggregate tests were also
rerun after adding old-price counts. The local SQLite suite passes 55 tests and
skips five PostgreSQL-specific concurrency cases. Six Node tests cover zoom
levels, freshness/status precedence, safe labels, marker signatures and degenerate
sparklines and labels remaining inside polygon boundaries. Browser QA passed at 1440×900 and 390×844, including:

- no station requests at zoom 6, 7, 8 or 10; correct aggregate fuel requests;
- region/department clicks and transition to viewport-only station requests;
- preservation of marker objects/icon DOM on unchanged refreshes;
- available/temporary rupture/old-price states and an updating selected card;
- navigation links, sheet expansion, Escape/close, lazy history and safe services;
- empty viewports, HTTP failures retaining data, and deliberately late responses;
- geolocation allowed/denied and no precise coordinates in analytics;
- no horizontal overflow or JavaScript page errors.

Deterministic API fixtures verify these edge cases; a separate real-data run
checks actual OSM brands/positions and the current map layers. QA suppresses
advertising/analytics/geocoding/tile requests; a blank basemap in screenshots is
intentional. Existing local Playwright/Chromium under RobCore is reused rather
than introducing an application runtime dependency.

```powershell
python -m pytest tests -q
node --test tests/map-utils.test.cjs
$env:TEST_POSTGRES='1'
python scripts/robcore-db.py --role owner run -- python -m pytest tests -q -p no:cacheprovider --basetemp=.private/pytest-m5
Remove-Item Env:TEST_POSTGRES
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py --script scripts/verify_map_ui.cjs
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py
python scripts/robcore-db.py run -- python benchmarks/api.py --during-sync --output benchmarks/api-map-redesign.json
```

Browser report: `benchmarks/map-ui.json`. Screenshots are retained under
`.private/map-*.png`; real-data screenshots use `map-real-…` and `enrichment-…`.
The national benchmark also checks that existing OSM brand metadata and corrected
positions survive ingestion; government display coordinates may follow official
updates for stations enriched by name only.

The follow-up UI checks cover viewport cluster expansion, the supplied logo,
absence of reload, hiding never-distributed fuels, service icons and no daily
schedule for 24/24 stations. Pure-helper tests also verify cluster membership,
historical fuel retention, safe local logo paths and centered single-point charts.

## Measured national refresh

On the local RobCore clean VM, the final HTTP benchmark completed **282 reads
during a fresh national import, with zero errors**:

| Endpoint | Reads during import | p95 |
| --- | ---: | ---: |
| Viewport stations | 71 | 129.48 ms |
| Station detail | 71 | 153.96 ms |
| Aggregate zones | 70 | 3.64 ms |
| Health | 70 | 331.95 ms |

Across all before/during/after checks, each of 102 map requests executed one
application SELECT; all 101 aggregate requests executed **zero SQL queries**.
The largest aggregate JSON response measured **14,001 bytes** before transport
compression. The importer recorded 26,457 ms of DB work for 9,812 stations,
with 35 genuinely changed price observations appended. All **9,526** records
with an OSM name and/or corrected OSM position retained that enrichment.

These are local/SSH measurements, not a production capacity guarantee. The
benchmark excludes separate recap rebuilding; recap was rebuilt after the
measurement. Raw results are in `benchmarks/api-map-redesign.json`. Frontend
requests have a 12-second timeout as well as cancellation/version guards; a
timeout retains the last known display and allows retry.

## Station filters

The map header's **Filtres** button groups the existing rupture switch,
**Ouvertes maintenant**, and the service selector. Apply combines enabled
filters and stores the preferences locally. The map shows regional and
departmental aggregates at zoom levels 6–10. Filters apply when individual
stations are shown.

Opening uses reported hours and 24-hour pumps, in the station's local time
zone. A station with unknown hours is excluded from an open-only result.
The service filter checks reported services such as automatic or manual
washing. The station's opening status does not establish a service's hours.

`GET /stations` accepts optional `open_now=true` and `service=lavage`
parameters. Related labels are grouped into lavage, gonflage, boutique,
restauration, toilettes and douches. The endpoint keeps one database query,
then filters a bounded set of viewport candidates before applying the
requested result limit. It flags truncation when there are more candidates
than the 4,000-row scan limit. The default query keeps its previous result
limit and payload.

No schema or environment changes are required. Restart the application to
serve the new query options. The browser test covers combined filters,
the rupture switch, and aggregate-only loading while zoomed out. The
backend tests cover opening in overseas time zones, missing hours, and
matching rows past the unfiltered result limit.

## Sharing stations

The station panel header includes **Partager la station**. Copy its link or
open the device's sharing menu when supported. If clipboard access is
unavailable, the link is selected for manual copying. Dismissing the system
share sheet keeps the link available.

A public link such as `/station/13122001/e10` contains the official station ID
and selected fuel. This keeps visitor information out of the URL. Opening
the link resolves the latest display coordinates in one
query and opens the station on the map in the chosen fuel. The share address
uses the current site origin. A local development address is intended for
testing on that machine. Public recipients need a reachable deployed origin.

The station's price and availability are loaded when opened, including an
outage or missing price. Local fuel and filter preferences are preserved.
The installed app displays its offline page if the link is opened without
network access. Retry opens the same station when connectivity returns.

No schema change is needed. Restart the web application for the share route.
Backend tests check the permanent share address across position changes.
The browser check uses RobCore data and exercises the share sheet interface
with a stub, clipboard fallback, deep link and recovery from offline mode.

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_station_sharing.py -q
node scripts/verify_station_share_ui.cjs http://127.0.0.1:8010
```
