# Stations sur mon trajet

Open **Trajet** on the map, enter two French towns or postcodes and select a
maximum extra driving distance of 2, 5, 10 or 15 km. Choose the intended town
when the lookup offers several matches. The selected map fuel applies to the
search. Each result shows the price and the extra distance and time for a stop.
Select a station to open its usual map details and navigation. The base route
stays visible until the route is cleared or the search inputs change.

The route starts and ends at the commune centres from the official
[API Géo](https://geo.api.gouv.fr/decoupage-administratif/communes). The browser
asks [OSRM](https://project-osrm.org/docs/) for the base route and then the
route through each shortlisted station. The detour is the difference between
the route distances, floored at zero when the route through the station happens
to be shorter. The time difference uses the same approach. The displayed route
and estimates use the driving model, without live traffic. A station marked
closed is closed at the time of the search.

The browser filters stations close to the route geometry and alternates
between lowest price and closest to the route to shortlist up to five. Only
verified detours within the requested distance appear, ordered by price.
Candidates outside the shortlist may also fit. The browser uses the existing
shared [FOSSGIS rate limit](https://map.project-osrm.org/about.html), with at
least 1.1 seconds between requests. A failed or cancelled road calculation
cannot produce an estimated detour presented as a road result. A provider
failure preserves already verified results and marks the search partial.

The browser sends commune queries to API Géo and waypoints to OSRM on search.
Fuellytics receives the selected fuel and at most 400 quarter-degree cells in
the body of `POST /trips/corridor`. This approximates the route area. Results
are bounded to 2,500 rows from one SQL query. The server applies the same
availability and freshness rules as price alerts. Search inputs and itinerary
geometry are kept in page memory. There is no database migration or new
configuration. Restart the application to load the endpoint and serve the
versioned assets. Rollback removes the route dialog, scripts and endpoint.

With the Fuellytics Anaconda environment, run `python -m pytest tests/test_trips.py`
and `node --test tests/route-search.test.cjs`. With the app running locally,
`node scripts/verify_route_search_ui.cjs http://127.0.0.1:8010` checks the flow
at 320, 390 and 1440 px with deterministic fixtures. Add `--live` for the
API Géo, OSRM and PostgreSQL integration check. The live Aix-en-Provence to
Pertuis test on 7 December 2026 returned a 29 km route and five E10 stops within
the 5 km allowance.
