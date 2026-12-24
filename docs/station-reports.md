# Station corrections and moderation

Open a station card and choose **Signaler une erreur**. Reports can cover an
incorrect price, a rupture, a brand or an inaccurate location. Price reports
record the stated price and fuel. Brand and location reports require a short
correction, such as the correct brand name or the address of the entrance.
The form works without an account and asks for no contact information or GPS
position.

The queue at `/admin/reports` is linked from the existing admin dashboard and
uses the same HTTP Basic credentials. The moderator can compare price and
rupture reports with the current source, then mark the report as verified or
close it without action. The verified and dismissed filters preserve the
decision, moderator and date. A concurrent decision can change a pending
report only once. A repeated submission with the same identifier and content
returns the original success result.

The report affects the queue only. Moderation does not update government
prices, stock status, brand metadata or display coordinates. Verified source
corrections can be applied through the existing import or enrichment process.
The app renders comments as plain text in the moderator's browser.

Reports are submitted to `POST /stations/{id}/reports`. Submissions and
decisions require the configured origin in `PUBLIC_BASE_URL`. Each web worker
allows five anonymous submissions per client over ten minutes. The limiter
keeps transient client addresses in bounded memory. The database stores the
report, station ID, timestamp and decision rather than visitor IPs. The
moderation endpoints are private and non-cacheable.

Alembic revision `0005` adds `station_report` and its indexes in the existing
Fuellytics database on RobCore. No new environment variables are required.
Apply the migration with the existing owner handoff and restart the web
application. The runtime role needs SELECT, INSERT and UPDATE on the new
table. An application rollback can leave the additive migration in place.
Downgrading it deletes the queue and its decision history.

The revision and runtime rights were checked on PostgreSQL RobCore. The
report tests passed on SQLite and disposable PostgreSQL schemas. They cover
origin and authentication, validation, request limits, retries, and decisions
that preserve the source rows. The browser test submits and reviews synthetic
reports at 1440 and 390 px against isolated SQLite.

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_station_reports.py -q
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py
```
