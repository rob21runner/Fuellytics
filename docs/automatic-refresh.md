# Automatic refresh

The RobCore VM has run the web app and the thirty-minute
`fuellytics-sync.timer` since 8 December 2026. Its first refresh completed
successfully in 47 seconds and processed 9,836 stations. A parallel check
completed 308 HTTPS reads of health, map stations, city trends, and recap data
during that refresh. Check `systemctl list-timers fuellytics-sync.timer`,
`journalctl -u fuellytics-sync.service` and `GET /health` on the server.

The Windows scheduler below is the previous setup and remains available for
local development or rollback. The existing task is disabled on this machine.

## Previous Windows setup

The Windows Task Scheduler task **FuellyticsSync** remains installed.
It runs every thirty minutes in the existing Anaconda **Fuellytics** environment,
under the current Windows user's limited token, without a console window or
stored Windows password. It is visible in Task Scheduler.

The local interval was changed from ten to thirty minutes on 2026-10-26.
Earlier ten-minute timing evidence below remains a record of that earlier setup.
For the handling of stations whose source prices disappear, see
[stations without current prices](missing-station-prices.md).

The local development app on Windows reads `static/recap` from this checkout.
Running the worker on the same host publishes region/department summaries where
the web app actually reads them; PostgreSQL remains in the RobCore clean VM.
There is no recurring scheduler or national download in the HTTP process.

## Operation

The task starts `scripts/sync_worker.py` with Anaconda's `pythonw.exe`:

1. Acquire a local lock covering import and recap publication.
2. Open the verified private SSH connection using RobCore's existing runtime
   handoff and inject DATABASE_URL before importing application DB modules.
3. Run the existing bulk importer, including its PostgreSQL advisory lock,
   sync audit, history deduplication and rupture lifecycle.
4. After the data transaction commits, rebuild and atomically publish all six
   recap files. Existing cached map data reloads when each file's timestamp changes.
5. Dispose DB connections and close the SSH tunnel.

The importer runs in the worker process, rather than an orphanable child
importer. Scheduler `IgnoreNew`, the local file lock and the existing database
advisory lock prevent overlapping work. The task has a ten-minute execution
limit. Last known data remain readable if a later refresh fails.

To use the Windows task, keep that user logged in and the RobCore VM running.
The task does not wake the machine or automatically start/stop the VM.
It continues when the browser is closed. `StartWhenAvailable` lets Windows run
missed work after availability resumes; it does not recreate missed price history.

## Manage the task

From the project directory:

```powershell
./scripts/windows-sync.ps1 -Action Status
./scripts/windows-sync.ps1 -Action Run
./scripts/windows-sync.ps1 -Action Disable
```

`Run` starts one immediate execution. `Disable` stops future automatic runs;
an already running job is allowed to finish. To enable/install again:

```powershell
./scripts/windows-sync.ps1 -Action Preview
./scripts/windows-sync.ps1 -Action Install -IntervalMinutes 30
```

The default executable is the verified existing
`E:\Python\Anaconda\envs\Fuellytics\pythonw.exe`. On another machine pass
`-PythonWindowless <absolute-path>` explicitly. The script refuses to overwrite
an unrelated task with the same name. The actual registered XML and reviewable
definition are saved in ignored `.private/fuellytics-sync-task.xml` and
`.private/fuellytics-sync-definition.clixml`; neither contains DB credentials.

For production Linux deployment, use the existing systemd service/timer samples
with the actual runtime secret and Python environment, and share recap storage
with the web process. Do not enable both schedules for the same application.

## Status and failure handling

Private local audit files:

- `.private/sync-worker-status.json`: atomically published run ID, phase,
  status, timings, public import counts and last full worker success.
- `.private/sync-worker.log`: rotating operational log, at most four 1 MB files.
- PostgreSQL `sync_run`: authoritative fuel-import audit.

Phases are `connecting`, `importing` and `aggregating`. Exit codes are 0 for
success or a lock skip, 2 for a partial import and 1 for failure. Partial imports
still rebuild recap but do not advance the last fully successful timestamp.
An aggregation failure is visible even if fuel data already committed safely.
Raw exception messages and connection credentials are excluded from status/logs.

`GET /health` reports DB connectivity and age of the last fully successful fuel
sync. It returns degraded status when data age exceeds 60 minutes by default
(`SYNC_STALE_SECONDS=3600`), leaving a margin for the thirty-minute schedule.
When changing the interval, adjust this threshold in the web process environment. If prices are
fresh but the job failed in `aggregating`, inspect the private job status and
rerun after resolving the publication error; previous complete recap files remain.

## Measured verification

The first real scheduled-task execution on **2026-10-26** completed in **47.6 s**,
including connection setup, official download, bulk import and all recaps:

- 9,820 stations, 30,219 price observations, eight newly seen station identities.
- Zero malformed station records; 9,317 genuine new history observations.
- 350 successful HTTP reads during the job, with no errors.
- Map p95 155 ms; detail p95 160 ms; zone aggregate p95 4 ms; recap p95 11 ms.
- The manual Total Ventabren position remained unchanged.
- `/health` changed from stale/degraded to fresh/OK.

These are local measurements over the SSH connection, not a production SLA.
The exact task run, observed phases, latencies and health snapshots are recorded
in `benchmarks/scheduled-worker.json`.
The first automatic time trigger subsequently started the next job at 12:45:01
local time. It succeeded in 40.2 seconds, with 152 new price observations and
zero malformed records. `benchmarks/scheduled-worker-recurrence.json` records
a completed recurring job, matches it to the registered ten-minute trigger
and validates the exported XML.

An additional read-only audit is in `benchmarks/source-time-audit.json`. Five
sampled API timestamps preserved the XML wall-clock value while carrying a UTC
offset; interpreting the XML's wall clock in Europe/Paris gives a one-hour
difference on this winter-time date. An earlier snapshot counted 314 current
prices more than five minutes ahead of the DB clock. This suggests an upstream
timezone interpretation mismatch, rather than an import clock error. The
schedule does not rewrite those source timestamps or historical observations;
any correction needs separate source verification and an audited migration.
Health freshness uses the actual observation/import clock, not that maximum
upstream price timestamp.

```powershell
python -m pytest tests/test_sync_worker.py tests/test_recap_publication.py tests/test_data_path.py -q
python benchmarks/scheduled_worker.py
```

The benchmark triggers the actual installed task and reads the public APIs while
it runs, including `/recap` during publication. It uses a fixed public viewport,
not a real user's location. Unit tests cover success, partial import, lock skips,
connection/import/recap/cleanup errors, secret redaction, local exclusion and
atomic status publication.
