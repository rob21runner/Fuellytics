# Milestone 4 — OSM brands and display positions

## Source and boundaries

The MVP downloads the small [Stations service extract published by
OpenStreetMap/Osmose-QA](https://www.data.gouv.fr/datasets/stations-service-1),
then matches its fuel objects **locally**. The resource is an approximately
497 KB bzip2 CSV and is described by its publisher as a daily merge using the
government station reference. It is a derived OSM extract, not a raw Geofabrik
PBF. A saved Overpass JSON `elements` extract is also accepted, including way
centers. This job never queries Nominatim or sends station batches to Overpass.

The CSV includes government-only fallback rows and approximate merged rows.
Both `opendata` and `osm~opendata` origins are excluded, as are missing/invalid
OSM IDs, duplicate objects, non-fuel objects and explicitly disused objects.
Conflicting duplicates are all excluded rather than choosing an arbitrary row.

Only the consumer-facing OSM `brand`, falling back to `name`, and OSM positions
can enrich the station. Prices, fuel offering, ruptures, official address,
services and opening hours continue to come solely from the government feed.
The merged source's fuel/price/service tags are never imported. Generic absent
name values and Osmose `DELETE TAG` placeholders are not displayed as brands.

OSM source data is ODbL; see the publisher's license and
[OpenStreetMap copyright/attribution](https://www.openstreetmap.org/copyright).
Map attribution links to this page; enriched station cards also credit OSM.
No third-party brand logos are downloaded or embedded.

## Conservative matching

- Compare against **official** coordinates, never a previous corrected position.
- Search a local spatial grid; maximum haversine distance **100 metres**.
- Reject a candidate whose government reference names a different station.
- An exact station reference within the radius scores **0.99**.
- Otherwise proximity starts at 0.50–0.65. Matching postcode, road/address and
  house number can raise confidence. Nearest alone cannot apply a change.
- Acceptance threshold **0.90**. Close competing scores (gap below 0.08) are
  ambiguous. One OSM object cannot be claimed by two government stations.
- Unmatched, ambiguous and low-confidence stations remain usable unchanged.

### Name lookup by exact identity (coverage correction)

The 100 m limit remains mandatory for **spatial matching and display-coordinate
corrections**. It originally also suppressed many names despite a unique exact
government reference. Name lookup now has an independent identity-only path:

- One active OSM fuel object must reference exactly that one government ID.
- A usable OSM brand/name must exist; competing reference objects are rejected.
- An explicitly conflicting postcode blocks the lookup. A missing postcode is
  not treated as evidence of a mismatch.
- A 2 km separation is the sanity ceiling on this identity lookup; beyond that,
  the record remains for review. This does not authorize any spatial correction.
- The name is applied only to a station currently missing a name, at confidence
  0.98, without modifying display/original coordinates, location source or
  location confidence. Existing/manual/higher-confidence names are protected.

The audit records `matched_brand_only` in previews and `applied_brand_only`
after application, with `name_only_no_position_change` in its signals. The DB
update carries an explicit boolean guard for location updates, separate from
the brand guard; a reference-name match cannot accidentally move the marker.
`scripts/diagnose_missing_names.py` provides a read-only diagnosis, and
`scripts/check_name_coverage.py --before` followed by the same command without
the flag compares all coordinate/provenance fields before/after application.

The first coverage correction added **2,664 names**, bringing the total from
6,790 to **9,454 / 9,812 stations (96.35%)**. All display/original coordinates,
location sources and location confidence values were compared before/after:
**none changed**. `benchmarks/name-coverage.json` records the result. A station
that acquires a name between preview and application is also protected by the
DB update condition, not just by the preview's Python check.

The 358 remaining unnamed stations break down as follows in this source:

| Reason | Count |
| --- | ---: |
| Referenced OSM object has no usable brand/name | 114 |
| No exact reference in this extract | 54 |
| Multiple referenced OSM objects | 50 |
| Unique reference but separation exceeds the 2 km sanity limit | 116 |
| Explicitly conflicting postcode | 24 |

No generic label or neighboring retailer is substituted for an unknown name.
The UI attribution distinguishes a name sourced from OSM from a position
sourced from OSM. Both desktop and mobile smoke tests passed on station 1000008:
its recovered TotalEnergies name is visible while its marker remains on the
government position. Reproduce this case with
`python scripts/verify_enrichment_ui.py --station-id 1000008` through the RobCore
runtime wrapper. Aggregate UI results are in
`benchmarks/enrichment-ui-1000008.json`; the extract's independent name and
position policies require no new database migration.

Confidence measures the strength of the identity match; it does not certify
the date of an OSM survey or guarantee a brand has never changed. The stored
`brand_updated_at` is when Fuellytics observed/applied the OSM label, not an
invented upstream survey timestamp. Extract checksum, chosen OSM object,
distance, candidate values and matching signals remain auditable.

Both brand and position have independent guards: manual/unrecognized sources
are protected; a previous higher confidence is never replaced by a lower one.
Equal-confidence OSM data can update an OSM match. Missing brand data never
clears an existing name. The update also compares the preloaded official
coordinates, postcode and address with their DB values under the update lock;
a changed official record invalidates that plan until the next run.

## Storage and concurrent workers

Alembic revision **0003** adds `enrichment_run` and `enrichment_match`. No station
column rewrite is required: brand and coordinate metadata already existed.
Each applied run stores source URL/checksum, counts, outcome and per-station
decisions, including rejected candidates. A failed write transaction rolls back
both the enrichment and its match audit; the run is marked failed separately.
Preview mode does not write station or audit tables.

`latitude/longitude` remain the public display position, and
`official_latitude/longitude` retain government data. Applied locations have
`location_source=osm`; brand provenance includes `osm:node/...`, `osm:way/...`
or `osm:relation/...`. Station detail exposes brand provenance/confidence and
the display/original location. The compatible history response now includes
brand metadata so the existing station card can display the heading.

Enrichment has its own PostgreSQL job advisory lock. Fuel and enrichment jobs
prepare independently, but use a **shared transaction advisory lock for their
DB write phases** to avoid row-lock cycles between the two writers. The HTTP
API never takes either lock. Reads continue on committed data through MVCC.

Government upserts also preserve enriched display values using SQL `CASE`
conditions against the row's current provenance, rather than a stale preloaded
Python decision. This protects a correction committed after an import began,
including updates from a writer outside the shared-lock protocol. Enrichment
never runs as part of the ten-minute price job or HTTP startup.

## Running it (Anaconda Fuellytics / RobCore)

```powershell
conda activate Fuellytics
python scripts/robcore-db.py --role owner run -- python -m alembic upgrade head

# One static download, local dry run; no station changes:
python scripts/robcore-db.py run -- python enrich_stations.py --download

# Inspect .private/enrichment-report.json, then apply the saved extract:
python scripts/robcore-db.py run -- python enrich_stations.py --apply

# Or refresh the extract and apply in one authorized job:
python scripts/robcore-db.py run -- python enrich_stations.py --download --apply
```

Use `--source <path>` for a different saved CSV/bzip2 or OSM JSON extract and
`--report <path>` to retain a separate report. The runtime role applies data;
only the owner performs migrations. No extra DB credentials are introduced.
The source download has TLS verification, connect/read timeouts, validation
before replacement, and atomic local file publication. Download/parse failures
make no station changes; malformed or unusable extracts fail rather than clear
previous matches. There is no network retry loop or external per-station call.

`deploy/fuellytics-enrichment.service` and `.timer` provide an optional weekly
job, independent of the ten-minute fuel sync. Adapt user, Python path, project
directory and secret environment file to the actual deployment. Systemd's
state directory holds the extract/report. The timer is supplied, **not enabled
automatically on the existing VM deployment**.

Restart a running Uvicorn process after code changes, then reload the browser.
The station card shows the text brand where available. Markers already use
the API's display coordinates. The full marker/mobile redesign is Milestone 5.
Source attribution is rendered separately; OSM labels use `textContent` so a
name is not treated as HTML. Geolocation remains in the browser for map
centering; its analytics event no longer includes precise coordinates.

## Rollback and diagnostics

Review `.private/enrichment-report.json` or the per-run audit through RobCore's
reader/explorer. A preview can be repeated without writes. Failed/unmatched
later runs do not erase successful previous matches. To undo an accepted match,
use an operator-reviewed targeted data correction: restore display coordinates
from that station's official coordinates and remove only the erroneous OSM
provenance/brand, retaining the audit. Do not downgrade migration 0003 or clear
all station metadata as a routine data rollback. Manual corrections with an
explicit manual source are protected from the next OSM run.

### Reviewed correction: Total Ventabren (13122001)

The official position (43.541170, 5.271150) is approximately 345 m from the
fuel canopy in OSM way 65720109. The automatic 100 m match correctly refused
to move it; only its brand was enriched. Following the specific user report,
the current OSM way was checked: exact unique `ref:FR:prix-carburants=13122001`,
fuel canopy geometry, operator M. L. Daret, and business phone consistent with
the station directory. Its canopy centroid is 43.5428076385, 5.2747875276.

This reviewed exception uses `location_source=manual:osm:way/65720109`, leaving
official coordinates, prices and stock state untouched. Both normal fuel sync
and automatic OSM enrichment preserve it. Enrichment run/match audit stores
the source URL/checksum, previous display position, distance and review reason.
No global match radius or unrelated station position is changed.

Operator reproduction (saved response from the verified OSM way/full endpoint):

```powershell
python scripts/robcore-db.py run -- python scripts/correct_station_location.py --source .private/ventabren-osm.json --station-id 13122001 --osm-object way/65720109 --reason "User report, exact reference and canopy reviewed"
# Inspect preview, then repeat with --apply to write and audit the correction.
```

The tool requires a unique exact government reference, active fuel-canopy way,
closed non-degenerate geometry and an interior centroid. Preview does not write.
Reapplying the same correction is idempotent. It is an operator tool, never an
anonymous-report endpoint or a step in national fuel ingestion.

## Validation on the local RobCore database

The first applied extract has SHA-256
`94d599eefe9181c465c1118f6498ed1c172c78414ccb8adbf5cc08cb15fe64e2`.
Of 12,540 source rows, 12,510 were usable and 30 were excluded. For 9,812
government stations:

| Decision | Count |
| --- | ---: |
| Applied/reverified OSM display position | 6,862 |
| Of those, with a text brand/name | 6,790 |
| No usable nearby match | 2,899 |
| Low confidence | 20 |
| Ambiguous | 31 |

All applied matches in this extract had an exact government reference and
confidence 0.99; maximum accepted distance was **99.96 m**. Positions already
agreeing with the official point may also be reverified, so “applied” does not
mean every point moved. Raw aggregate results: `benchmarks/enrichment-summary.json`.
There are **6,740 positions over one metre** from the official point, including
4,593 over 25 metres.

Chromium smoke tests passed at **1440×900** and **390×844**, using a real marker
click after the splash closes. The TotalEnergies heading is visible, attribution
is present, and marker coordinates equal the API's corrected display position.
No page errors occurred. QA blocks advertising, analytics, geocoding and tile
requests; the screenshot's blank map background is intentional. Local previews
are `.private/enrichment-1440.png` and `.private/enrichment-390.png`.

The final national concurrent HTTP refresh verified exact preservation of all
**6,862** previously enriched names/positions. It completed **212 HTTP reads**
during the importer with zero errors: map p95 **128.07 ms**, detail p95
**151.87 ms**, health p95 **306.75 ms**. All 102 measured map requests used one
application SELECT. The importer reported **26,264 ms** of DB work. These are
local RobCore/SSH measurements, not a production capacity guarantee. Raw report:
`benchmarks/api-enriched-concurrency.json`. Recap was rebuilt separately after
the measurement so the Stats page also uses the latest committed data.

**48 PostgreSQL tests passed** after the shared writer-lock change. An additional
unit test verifies that a bad download preserves the previous extract. Tests cover reference/address matching,
distance limits, ambiguity, duplicate/non-OSM/disused sources, preview-only
behavior, provenance, rollback, manual/higher-confidence protection, stale
official-record plans, API visibility and interleaved price/enrichment writes.

```powershell
python -m pytest tests -q
$env:TEST_POSTGRES='1'
python scripts/robcore-db.py --role owner run -- python -m pytest tests -q -p no:cacheprovider --basetemp=.private/pytest-m4
Remove-Item Env:TEST_POSTGRES
python scripts/robcore-db.py run -- python benchmarks/api.py --during-sync --output benchmarks/api-enriched-concurrency.json

# Optional UI QA reuses RobCore/frontend/node_modules/playwright + its Chromium:
python scripts/robcore-db.py run -- python scripts/verify_enrichment_ui.py
```
