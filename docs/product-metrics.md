# Product usage metrics

The **Usage de Fuellytics** section in `/admin` covers the selected period.
Periods use calendar days in Europe/Paris. The dashboard offers 7, 30 and
365 days and previous/next periods. `GET /api/admin/product` accepts
`from` and `to` dates, with both days included and a maximum of 366 days.
The response contains aggregates and requires existing admin credentials.

- **Station and navigation.** A successfully opened station detail gets an
  ephemeral ID. A launch counts when a navigation app link is selected. A
  detail refresh, choosing another fuel in the same card or opening the app
  chooser does not count as another detail. Repeated launches from the same
  detail count once in the rate. Both events must fall within the period.
- **Comparisons.** The dashboard counts submissions and separates road
  results, straight-line estimates and missing or failed results. A cancelled
  calculation may contribute only a submission.
- **Fuel and city.** Fuel changes on the map and stats page count as
  selections. City search counts the known commune selected from
  `/prix-carburant`. It excludes the raw query, the postcode typed, and
  city pages opened directly from a shared link. Only the ten most selected
  cities are shown.
- **Advertising.** With analytics consent, an impression counts when at
  least half of Fuellytics' contextual banner is visible in the active page.
  Historical splash values are retained; new launches have no advertising. The station slot counts once per
  station detail opening. Premium visitors do not have a banner to measure.
- **Sans Pub.** Opening Stripe Checkout is measured with consent. Confirmed
  payments come separately from Stripe-verified purchase records and include
  subsequently refunded payments. Test and live modes are separate. These
  totals use different populations, so the dashboard does not show a purchase
  conversion percentage.

The browser and ingestion endpoint both require audience-measurement consent.
Product events store only validated dimensions, the existing anonymous
analytics ID and an ephemeral view ID for navigation matching. They carry
no coordinates, raw search terms, route data, email addresses or payment IDs.
Existing first-party consent and opt-out controls also apply on the city pages.
The older raw admin endpoint retains legacy analytics records only.

No schema, credential or configuration change is needed. Restart the web
application to load the aggregate endpoint and deploy the versioned assets.
Rollback can leave the added interaction event types in the existing table.
The browser QA uses an isolated SQLite instance and synthetic ad and route
responses. The backend tests also pass with an isolated PostgreSQL schema on
RobCore.

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_product_metrics.py -q
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' scripts/verify_station_reports_ui.py --analytics
```
