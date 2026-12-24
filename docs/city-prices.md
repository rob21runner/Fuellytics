# City fuel-price pages

The city directory at `/prix-carburant` accepts a town name or postal code.
For example, searching for 13100 with E10 opens
`/prix-carburant/aix-en-provence/e10`. When several towns match, the directory
shows their department and postal codes. Towns with the same name have a
department suffix in the URL. The directory uses the town and postal code
reported for stations in the government feed.

City pages are rendered on the server. They show the current selected-fuel
price and availability, the price timestamp in Europe/Paris time, station
hours when known and distinct states for outages and old information. The
minimum and average use only recent prices of available fuel. Switching fuel
opens its own page. Map links centre the town or open a station card, keeping
the link's fuel for the visit. The map can still request geolocation on load.
A shared town or station location takes precedence over automatic GPS zoom.

Open **Tendance locale** to compare E10 or the selected fuel with its price
24 hours and 7 days earlier. Each change is an average of price differences
for stations with comparable observations at both ends of that period. The
daily chart uses a single set of stations across seven dates. Previous dates
use local end-of-day prices, and today's point uses the current prices.
The history is reconstructed from official price timestamps and reported
stock-outs. The trend excludes prices dated in the future, observations
during a reported stock-out and prices more than seven days old at the
comparison date. The configured freshness limit can reduce this window.
If there are too few observations, the panel says so.

The trend is loaded separately from
`/prix-carburant/{ville}/{carburant}/tendance` on first opening the panel.
The endpoint has a 60-second cache and uses existing price and rupture history.

The city directory refreshes its catalog every five minutes. Once warm, each
city page reads the station and selected-fuel rows in one SQL query. Prices
come from the current tables, outside the catalog cache. The PostgreSQL
RobCore test served Aix-en-Provence's E10 page in 131 ms after the catalog
loaded, and generated 22,476 sitemap URLs from the test environment.

`/sitemap.xml` lists canonical pages for fuel types sold in each town.
`/robots.txt` advertises the sitemap. The previous `/static/sitemap.xml` path
redirects to it. Search result pages and city/fuel combinations without
distribution carry `noindex`. Set the existing `PUBLIC_BASE_URL` to the
public HTTPS origin when deploying, so canonical and sitemap URLs point to
the public site. See [Google's sitemap documentation](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap).

No schema migration is required. Restart the web application and deploy the
versioned assets. Rollback removes the city router, template, stylesheet and
discovery links. Data already in PostgreSQL is unaffected.

The SQLite tests cover fresh-price summaries, safe HTML rendering, canonical
redirects, name and postcode matching, homonyms, comparable price trends,
reported stock-outs and sitemap contents. The
browser test uses RobCore at 320, 390 and 1440 px, and checks city search,
fuel changes, lazy loading of the trend and direct links to the map and
station details.

```powershell
& 'E:\Python\Anaconda\envs\Fuellytics\python.exe' -m pytest tests/test_city_prices.py -q
node --test tests/map-utils.test.cjs
node scripts/verify_city_prices_ui.cjs http://127.0.0.1:8010
```
