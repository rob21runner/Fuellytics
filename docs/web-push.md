# Price notifications outside the app

Save a price threshold in **Favoris**, then select **Activer les
notifications**. The browser asks for permission. Notifications are
independent of analytics consent and apply to this browser installation.
The map uses the same station and fuel thresholds as the in-app alerts.
Selecting a notification opens the favorites list. On iPhone and iPad,
start Fuellytics from the Home Screen web app to enable Web Push.
[WebKit on iOS Web Push](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

After each successful scheduled fuel import, the worker checks stored
thresholds against current observations. A price strictly below a threshold
can trigger one notice until an eligible price reaches or exceeds it again.
Outages, unavailable prices and stale observations never produce an alert.
The first eligible price after activation may already qualify. Several
qualifying fuels are grouped per device. The existing sync schedule
determines when observations are checked.

The worker processes up to 24 devices per sync with bounded delivery
timeouts. Failed sends can retry on a subsequent sync while the price still
qualifies. The app removes expired endpoints and subscriptions untouched for
a year. Delivery uses encrypted Web Push with a VAPID key and sends only to
approved Google, Mozilla and Apple push hosts. Browser and OS settings can
affect delivery. A push failure is recorded separately from data import.

An opted-in browser sends its push subscription and thresholds to Fuellytics.
No account, visitor GPS or analytics ID is needed. A hashed browser credential
authorizes settings changes. Disabling notifications deletes the server
subscription and rules while the in-app thresholds remain on the device.
Offline edits to in-app thresholds are retried when the favorites dialog
reopens and can communicate with the server.

## Deployment

Install the requirements including `pywebpush` in the Fuellytics environment.
Apply Alembic revision `0006` through the existing owner DB handoff before
restarting the web process. The Windows worker and the Linux importer both
run the alert dispatcher following a committed, successful import.

For localhost, `scripts/init_local_web_push.py` creates a private VAPID key
under `.private/` and adds the local settings to ignored `.env`. It reuses an
existing local key. For deployments, set `WEB_PUSH_ENABLED=true`,
`WEB_PUSH_KEY_FILE` and `WEB_PUSH_SUBJECT` in the common server and worker
environment. Use a private P-256 PEM held by RobCore secrets, a public HTTPS
or mailto contact URI, and the HTTPS public origin in `PUBLIC_BASE_URL`.
Keep the same VAPID key across restarts. A key rotation requires enrolling
the browsers again. Web Push requires a secure site origin, with localhost
supported for development. [Push subscription requirements](https://developer.mozilla.org/en-US/docs/Web/API/PushManager/subscribe)

Set `WEB_PUSH_ENABLED=false` to suspend delivery and activation. Existing
subscribers can still turn notifications off. Rolling back application code
can leave both additive tables in place. Downgrading the migration deletes
the subscriptions and their synced thresholds.

## Verification

Backend tests simulate delivery and verify threshold transitions, ruptures,
old prices, retries, expiry, authorization, destination validation and
authenticated encryption. The browser test uses a stub push subscription
with real activation and removal endpoints, against isolated SQLite. Worker
tests exercise display and click behavior without sending notifications.

The optional `--real-push` check starts Chrome with a disposable profile,
creates an isolated SQLite subscription and sends one encrypted SP95 alert
through Google FCM. The check confirmed HTTP 201 and a visible notification
after closing the Fuellytics tab. It also checks that the notification's
destination opens the favorites dialog. The test keeps Chrome running and
unsubscribes the disposable profile afterward.

The `--real-push-restart` variant closes the isolated Chrome process with
background mode disabled before sending. Google FCM accepted the alert
while Chrome was stopped. After relaunching the same profile, Chrome
displayed the queued notification before any Fuellytics page reopened.
The dispatcher sets a 30-minute lifetime for queued notifications.

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_web_push.py tests/test_sync_worker.py -q
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py --push
node --test tests/price-notification-worker.test.cjs
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py --real-push
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py --real-push-restart
```
