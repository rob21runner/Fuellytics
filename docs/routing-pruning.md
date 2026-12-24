# Adaptive routing and opening status

The comparison now requests **up to five useful routes**, rather than filling
five slots even when the remaining stations cannot improve the result.

## Candidate selection

1. Keep existing fuel/price/coordinate validation and the bounded radius.
2. Exclude stations reported closed according to their official opening hours.
   Missing hours remain unknown. A closed selected station does not prevent a
   comparison of other candidates. If the globally lowest price belongs to a
   closed station, keep it as an informational reference, breaking price ties by
   nearest straight-line distance. It never becomes a departure recommendation.
3. Prioritize the selected station, nearest candidate, nearest known-open
   alternative, cheapest candidate and remaining price/distance frontier.
   Retain a reserve pool so discarding an initial candidate can expose others.
4. Calculate routes sequentially, reusing the existing provider-specific cache.
5. Before each next route, compare its straight-line lower bound against accepted
   return trips. Skip a candidate only if an accepted station has the same/lower
   pump price and an actual return-trip distance no greater than that bound.
   Closer, more expensive stations remain eligible because driving savings can
   offset pump price differences. Cheaper candidates remain eligible.
6. After road results arrive, filter recommendations again using actual return
   trips: remove any station with an equal/higher price and equal/longer distance
   than a known-open alternative, with at least one strict difference. This also
   removes a dominated selected station from recommendations, while preserving
   its individual cost calculation and explaining which open alternative wins.

The closed-price reference is shown separately with its closed status and an
explicit straight-line distance, without routing it or inventing a trip cost.
If every eligible station is closed, keep that reference visible and explain
that no alternative was found, making zero routing calls.

Straight-line dominance alone never proves a shorter road journey: bridges,
one-way roads and access restrictions can reverse that ordering. The lower
bound uses both legs, a 1% spherical-distance margin and 1.2 km allowance for the
accepted 300 m endpoint snaps. The selected station remains explicitly routed
when eligible. A route with unknown opening status cannot eliminate a known-open
alternative, and a historical price cannot eliminate a fresh-price candidate.

The five-route cap, request spacing, retry policy, cancellation, comparison
deadline and failure behavior remain. `requested_count` records attempted route
calculations (possibly served from memory), `skipped_count` records candidates
discarded by accepted routes and `closed_count` records schedule-closed stations.
`hidden_dominated_count` records post-route recommendation removals;
`compared_count` continues counting successful comparisons, and `ranked_count`
counts displayed recommendations. Financial estimates use the displayed prices,
including explicitly labelled historical assumptions where allowed.
The result includes corresponding station IDs for diagnostics; no coordinates
are added to persistent storage or analytics.

## Opening data

`station_opening.py` calculates `opening_state`, `opening_label`,
`opening_checked_at` and `opening_source` server-side. It handles Paris time,
summer/winter time, split intervals, overnight openings, explicit closed days,
24:00 endpoints and malformed/incomplete data. A 24h payment machine takes
precedence over closed counter hours. Labels explicitly qualify schedule-based
opening: unexpected closures and holidays cannot be inferred from weekly hours.

The government specifies that ordinary hours describe the **counter**, while
`automate-24-24` describes unattended 24h pumps. Unusable or incomplete hours
are not silently converted into a closed or open state.

Station detail displays opening status. The comparison's existing optional
`include_address=true` map query also retrieves hours and computes status in
the same SQL query. Ordinary marker payloads do not download the hours JSON.
No schema migration or importer change is required, and current fuel stock
remains separate from station opening.

## Before/after measurement

`benchmarks/routing-pruning.json` replays the user's price pattern: a nearby
2.359 EUR/L station, a 2.250 station with a measured 10 km return trip, and three
2.250 stations at 7, 8 and 9 km straight-line distances. With mocked route
responses and the unchanged OSRM pacing:

| | Before | After |
| --- | ---: | ---: |
| Route requests | 5 | 2 |
| Client comparison time | 4,419 ms | 1,107 ms |
| Best total-cost station | 2 | 2 |

This is a reproducible client-side benchmark, **not an upstream latency claim**.
The baseline source was saved privately before editing and its SHA-256 is in
the report. Run `node benchmarks/routing_pruning.cjs baseline` with that saved
file, and `node benchmarks/routing_pruning.cjs optimized` for the current code.

Node tests cover the price example, mathematical margins, road detours, unknown
hours, historical-price reliability and closed-to-open alternatives. Backend
tests cover hours and preserve the fixed single-query API behavior. Browser
tests reproduce two calls instead of five on both desktop and mobile, then close
the selected station and verify an open replacement without another HTTP call
thanks to the route cache. See `benchmarks/route-pruning-ui.json`.

Sources: [official government hours schema](https://www.prix-carburants.gouv.fr/rubrique/opendata/).
