# Milestone 8, first increment: local favorites

Save a station with the star in its details. The **Favoris** button next to the
rupture filter opens a compact, keyboard-accessible list. Choosing an entry
zooms to its position and opens the usual station details and navigation.

Favorites are free and do not require an account or advertising consent. They
are stored as up to 50 government station IDs in `fuellytics.favorites.v1` in
localStorage. Prices, addresses and user coordinates are not stored in that
preference. Clearing browser data removes the list; it does not sync across
devices. Changes from another tab are observed through the storage event.
Storage failures produce an error instead of pretending that a save succeeded.

## Price alerts: second milestone 8 increment

Expand **Alerte de prix** below a favorite and enter a price in €/L. French
commas and decimal points are accepted, with up to three decimals, between
0.001 and 9.999 €/L. The rule is **strictly below**: a 1.800 €/L threshold
does not match a 1.800 €/L price, but matches 1.799 €/L. Thresholds are stored
as integer thousandths, independently for each station and fuel, in
`fuellytics.priceAlerts.v1`. No thresholds are sent to the server.

The list highlights **Seuil atteint** when refreshed. The API provides
`price_alert_eligible`, applying shared availability and freshness rules:
non-distributed fuels, ruptures, unknown availability, absent/non-positive
prices, old prices and delayed source observations cannot trigger an alert.
A weekend price remains eligible while it meets the existing freshness rules.
Closed stations retain their opening status in the list; an alert is a price
observation, not a claim that the station is open.

In-app alerts are checked when opening favorites. [Web Push](web-push.md) is
available as an opt-in for notifications outside the app. Editing a threshold
updates the push subscription only when enabled. Removing a favorite removes
all its fuel thresholds.
Storage errors preserve the prior setting and show an explicit error. The list
continues to preserve saved preferences when the API fails.

## Current data and API

Opening the list fetches current prices and availability for the selected fuel.
Changing fuel refreshes an open list. There is no polling or favorites request
at startup. Ruptures remain visible in favorites even if the map hides them;
this filter continues to apply to map markers. Missing stations can be removed.
If refreshing fails, the saved IDs remain intact and a retry is offered.

`GET /stations/saved?ids=123&ids=456&fuel=E10` accepts 1–50 positive BIGINT IDs
and a supported fuel. It returns identity, display coordinates, the current
selected fuel status and opening status in **one SQL SELECT**, including a
missing current-fuel row without claiming that the fuel is not distributed.
Unknown station IDs are omitted. Results carry `Cache-Control: private, no-store`.
The ordered browser list determines presentation order. Existing bounding-box
map and detail routes are unchanged. Lower zoom levels still use aggregates.

No database migration or new environment settings are needed. Restart the
application for the new batch endpoint and deploy the versioned static assets.
Rollback removes the favorites UI, script and endpoint; existing station data
and harmless browser preference IDs are unaffected.

## Verification

- Backend: saved-list fixed query count, bounded input validation, selected-fuel
  refresh, ruptures, non-distributed fuels, missing current rows and station IDs.
- Node: local persistence, malformed/blocked storage, duplicates, safe IDs,
  50-station limit, removal, other-tab updates, no cached price/location fields.
- Browser: 1440, 390 and 320 px widths; empty state, save, reload, open/zoom,
  switching fuel to a rupture, API failure/retry, removal, no analytics request
  before consent and no legacy Google advertising request.
- Regression: the map UI checks retain aggregate zoom behavior, station markers,
  fuel controls, details and responsive layout.

Run with the Anaconda Fuellytics environment:

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_saved_stations.py tests/test_station_api.py -q
node --test tests/favorites.test.cjs
node --test tests/price-alerts.test.cjs
node scripts/verify_favorites_ui.cjs http://127.0.0.1:8010
node scripts/verify_map_ui.cjs http://127.0.0.1:8010
```

Browser results: `benchmarks/favorites-ui.json`; screenshots:
`.private/favorites-1440.png`, `.private/favorites-390.png`, `.private/favorites-320.png`.
The older hard-coded Google ad script was removed from the splash template;
configured contextual banners continue through the milestone 7 integration.

Milestone 8 includes [route search](route-search.md), [city price pages](city-prices.md),
[moderated station reports](station-reports.md) and [product metrics](product-metrics.md).
[Web Push](web-push.md) delivers opted-in threshold alerts. Real Stripe,
SMTP and campaign configuration for milestone 7 is still an operator task.
