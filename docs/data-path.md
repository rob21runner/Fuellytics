# Milestones 0–2: data path

## RobCore connection decision

Inspected the local `RobCore/docker-compose.yml`, `docs/connecter-postgresql.md`,
`docs/databases.md`, and `backend/app/project_database.py`. RobCore isolates apps
with one database per app on **projects-db**, separate from portal/Keycloak data.
Fuellytics therefore uses its own database's `public` schema, not the portal DB
and not an additional `fuellytics` schema. RobCore generates database/role names;
none are invented or embedded in source.

The running clean VMware guest exposes projects-db on its own loopback port
55432. `scripts/robcore-db.py` reads the existing guest address and SSH identity,
provisions `app-fuellytics` through RobCore's worker, and retrieves only this
app's owner/runtime handoffs into ignored `.private/robcore.*.json` files. It
opens a temporary SSH tunnel for each command and injects **DATABASE_URL** into
the child process without printing the URL or password. Protect `.private`
with your OS user permissions. Do not mount the whole RobCore handoff directory.

The owner applies Alembic migrations. The runtime only reads/writes app data;
the smoke check verifies it has no schema CREATE, superuser, role or database
creation privileges. RobCore's generated reader remains available to its data
explorer and backups. No changes to RobCore core tables or source are required.

## Local commands (Anaconda Fuellytics)

Use Anaconda's existing **Fuellytics** environment:

```powershell
conda activate Fuellytics
python -m pip install -r requirements-dev.txt
python scripts/robcore-db.py provision
python scripts/robcore-db.py --role owner run -- python -m alembic upgrade head
python scripts/robcore-db.py run -- python fetch_data.py
python scripts/robcore-db.py run -- python -m uvicorn main:app --port 8010
```

`--role` goes before `run`. In an unactivated shell use the absolute Anaconda
Fuellytics Python path for both the wrapper and child command. The VM must be
running; the wrapper never starts/stops it. It closes its tunnel when the child
exits. `.env` retains optional existing admin settings; an injected DATABASE_URL
takes precedence. Runtime and owner secrets never share an environment file.

For a production service on the RobCore host, inject the provisioned runtime
connection as DATABASE_URL. Use `postgresql+psycopg://` (plain `postgresql://` is
normalized). Use the verified host/port for the deployment network; Docker
loopback is not another container. `ENVIRONMENT=production` rejects SQLite.
Run `DATABASE_URL=<owner URL> python -m alembic upgrade head` separately before
starting the app. Never put a URL containing credentials in a shell history.

## Schema and compatibility

Names retained to preserve existing Python/API/admin consumers:

| Table | Responsibility |
| --- | --- |
| stations | Government identity/address, JSONB services/opening fields, original and display coordinates, reserved enrichment provenance |
| station_fuel_current | One row per station and each of six fuels; current price and availability |
| prix | Immutable upstream price observations, unique station/fuel/price/source timestamp |
| ruptures | Rupture lifecycle; one active event per station/fuel; event uniqueness also deduplicates closed observations |
| sync_run | Timing, outcome, source timestamp watermark, counts and sanitized error summary |
| interactions | Existing admin analytics model |
| enrichment_run / enrichment_match | Separate OSM job and per-station match audit (Milestone 4) |

`latitude/longitude` are display coordinates; `official_latitude/longitude`
retain government coordinates. `cp/ville/adresse/departement` retain their old
names. `services/horaires` remain compatible JSON strings alongside normalized
JSONB `services_data/opening_hours`. The separate [OSM enrichment job](enrichment.md)
is implemented in Milestone 4.

Original routes are preserved: `/`, `/overview`, `/about`, `/admin`,
`/stations/`, `/stations/{id}/history`, `/recap`, `/recap/price`, `/track`, and
`/api/admin/data`. `/health` is added. Milestones 0–2 changed ingestion;
[Milestone 3](station-api.md) now removes the map's N+1 query and adds station
details. Map/history JSON compatibility is covered by tests, with deliberate
availability filtering documented there. Historical chart range is not redesigned.

## Data migration and rollback

Migrations **0001/0002 target a clean database**. Do not stamp or upgrade the
old SQLite schema as though it were already normalized. Rebuild station/current
data from the official feed. Keep `fuel.db` read-only as an archive: its daily
mutated price rows and duplicated ruptures cannot be reconstructed into truthful
immutable history. `benchmarks/sqlite-audit.json` records schema/row counts.

`scripts/copy_legacy_analytics.py` copies the old interactions into an **empty**
PostgreSQL interactions table and updates its sequence; it refuses to overwrite
existing events. Run it once through the **owner** wrapper if retaining analytics
(resetting a sequence requires owner privileges):

```powershell
python scripts/robcore-db.py --role owner run -- python scripts/copy_legacy_analytics.py
```

It never changes SQLite or prints individual analytics records.

Back up the app DB using RobCore before upgrades. For rollback, stop the new
worker and web process, use the previous application revision with the archived
SQLite file and previous configuration, and retain the PostgreSQL DB for
reconciliation. New PostgreSQL writes are not copied back automatically.
Alembic downgrade drops normalized tables and is for empty test databases only,
not a production rollback strategy. No live source deployment is performed by
the local validation commands.

## Import behavior

The HTTP process does not create tables, schedule jobs, or import fuel data.
`fetch_data.py` is a standalone job. It downloads the uncapped national export
with TLS verification, bounded GET retries and connect/read timeouts. Parsing
validates GeoJSON and normalizes each station atomically. Bad station records
are skipped and counted; an entirely invalid feed fails. A malformed station
cannot close an existing rupture or partially overwrite its prices.

Three set-based reads preload station provenance, current prices and active
ruptures. Batched native `INSERT ... ON CONFLICT` writes replace per-station
lookups. The snapshot commits in one transaction. The session advisory lock is
held across download, parsing and commit. Contending jobs record skipped status.
Failures roll back data, record a failed sync and exit nonzero; no recursive
retries or exception swallowing. A killed process can leave a `running` audit
row; it cannot mark that attempt successful. Failed/partial imports do not
advance the last fully successful sync time.

History is added only when current source price/timestamp changes and uniqueness
also prevents replay duplicates. Missing optional fuel fields replace current
availability for valid observed stations. Definitive ruptures are not sold;
temporary ruptures are sold but unavailable. Missing ruptures close only for
valid observed stations; stations missing from a snapshot retain last-known
data and timestamps, rather than guessing their status. Existing enriched
display coordinates and provenance are preserved.

`source_updated_at` is the maximum observed price timestamp, not a claim that
the upstream export itself was last modified at that instant. Insert/update
counts refer to new/existing station identities; history inserts are reported
separately in job output. `database_ms` measures transaction work up to its audit
update, while benchmark total includes commit/tunnel latency.

## RobCore test deployment

On 8 December 2026 the version against PostgreSQL replaced the previous web
process at the VM's existing `fuellyticsgit.test.robcorp.net` test route.
Caddy still targets loopback port 8103 and RobCore still controls
`robcore-app-79723f8ad441.service`. A systemd drop-in points the service to the
staged release under `/srv/apps/fuellytics-releases/` and sets its own Python
3.12 virtual environment. The previous Git checkout and SQLite data remain
available for rollback. The deployed release came from the local working tree,
so the old Git checkout shown by RobCore does not identify this release.

The VM's HTTPS route was tested by resolving the test hostname to the VM
address. Normal DNS from Windows does not reach that VM. For local browsing,
the ignored helper `.private/open-fuellytics-robcore.ps1` forwards
`http://127.0.0.1:8011` via SSH. Use the actual HTTPS origin for Web Push
activation and other actions that require the configured site origin.
Production DNS, advertising and payment settings were not changed.

The web process and the VM worker both load the root-only
`/etc/fuellytics/runtime.env`. Keep the DB owner's connection out of that
file. Alembic revision `0006` was already applied when the web process switched.
The deployment uses a single VM timer `fuellytics-sync.timer` every thirty
minutes. The previous Anaconda task **FuellyticsSync** on Windows is disabled.

For code rollback on the VM, stop the VM timer and let any in-progress import
finish. Move
`/etc/systemd/system/robcore-app-79723f8ad441.service.d/40-fuellytics-postgresql.conf`
aside, reload systemd, then restart the managed web service. That restores the
old Git/SQLite application; PostgreSQL changes are kept separately. To resume
the Windows PostgreSQL worker instead, [re-enable the former thirty-minute
task](automatic-refresh.md#manage-the-task) only after the VM timer is stopped.

## Scheduling and health

Follow [automatic refresh and concurrent-read verification](automatic-refresh.md).
Adapt `deploy/fuellytics-sync.service` and `.timer` for another host's service
user, directory and Python environment. Each timer tick is spaced by thirty
minutes with bounded jitter. The service has a five-minute timeout. Keep
secrets in an operator-owned file. Avoid two active timers for the same
application and inspect the deployed revision before switching a worker.

Recap generation runs automatically after a successful/partial CLI import,
after the fuel snapshot commit. `--recap` remains a compatibility flag;
`--skip-recap` explicitly excludes it for isolated ingestion benchmarks.
`python fetch_data.py --recap-only` rebuilds all six recap files from committed
PostgreSQL data without downloading/importing again. File publication uses a
temporary file and atomic replacement: readers see the previous complete JSON
until the new one is ready. Failure preserves the previous file and exits
nonzero; it does not roll back committed fuel data. Today's recap uses available current prices, including unchanged
older source observations. Prior recap history remains the legacy compatibility
implementation; current zone aggregate tables are deferred. Region/department
map values use their latest available recap average. Recap status uses local
application logging rather than external notification webhooks.

`GET /health` reports DB status, last successful sync age and stale status;
`SYNC_STALE_SECONDS` defaults to 3600. Missing migrations or DB failure returns
503 with no database errors/secrets. A reachable DB with stale/missing data
reports degraded status. RobCore can monitor this endpoint and sync_run.

On the deployment candidate, use the public origin in `PUBLIC_BASE_URL` and
check that `/robots.txt` points to the intended HTTPS sitemap. Before directing
traffic to that candidate, verify a city trend and a station detail on mobile
while the worker is active. Check `/trips/config` for the routing host and
confirm capacity for the intended traffic with the operator. Run the
[payment and email checks](monetization.md#commercial-activation) before
enabling the ad-free offer.

## Repeatable verification

```powershell
python -m pytest tests -q
$env:TEST_POSTGRES='1'
python scripts/robcore-db.py --role owner run -- python -m pytest tests -q -p no:cacheprovider --basetemp=.private/pytest-pg
Remove-Item Env:TEST_POSTGRES
python scripts/robcore-db.py run -- python scripts/verify_runtime.py
python scripts/robcore-db.py run -- python benchmarks/current.py --download --output benchmarks/national-current.json
python benchmarks/baseline.py --source benchmarks/national.geojson --output benchmarks/national-baseline.json
python scripts/robcore-db.py run -- python benchmarks/current.py --source benchmarks/national.geojson --output benchmarks/national-repeat.json
```

The baseline contains frozen copies of the original importer/models. It mocks
only HTTP, notifications and recap and writes a temporary SQLite DB. It never
touches `fuel.db`. PostgreSQL tests use generated schemas removed afterwards;
they never truncate the imported app tables. The runtime smoke test checks
public pages/history/map and grants. It avoids optional lifecycle webhooks.
The existing UI has not been redesigned; mobile/location/ads tests are outside
this package. Detailed measured results are in `docs/benchmark.md`.
