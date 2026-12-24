# Milestone 6 — trip economics and navigation

Functional implementation is complete for the current local deployment.

| Requirement | Result |
| --- | --- |
| Consumption and liters settings | Stored locally without coordinates; validated input bounds |
| Routing provider abstraction | OSRM/FOSSGIS used automatically; IGN adapter retained internally |
| Trip fuel/cost | Actual return-trip distance and duration, consumption and reference fuel price |
| Detour cost, net saving, break-even liters | Shared Python Decimal / JavaScript rational fixture tests |
| Best nearby total cost | Up to five distinct candidates, including selected, nearest and cheapest when eligible |
| Rankings | Pump price, road-nearest and total cost |
| Adaptive routing | Up to five useful routes; accepted-route dominance skips unnecessary requests |
| Opening | Server-calculated Paris-time schedules, 24h pumps, closed exclusions and open alternatives |
| Historical prices | Allowed as explicitly dated assumptions, without modifying current availability |
| Route failure | Partial results exclude failed routes; total failure clearly labels aerial estimates |
| Navigation | One Y aller chooser for Google Maps, Waze and Apple Plans; no account required |
| Mobile and desktop | Reachable five-card results, stable map controls, compact actions and plain close icon |
| HTTP/privacy behavior | Explicit click, device-side routing, no precise location analytics/server route forwarding |

Verification includes backend formulas/API tests, Node tests, browser tests with
simulated OSRM, and live OSRM tests using only synthetic public coordinates.
`benchmarks/osrm-live.json` and `benchmarks/osrm-missing-price-live.json` record
five successful real road requests and cache reuse. Source audit confirms that
Ventabren's missing current prices originate upstream; its historical prices
remain separately available for estimated calculations.

## Commercial release decision

The OSRM software has a BSD-2-Clause license and no license or per-request fee.
It may be used commercially while retaining the required copyright/license
notices when distributing its code/binaries. This does not grant unlimited use
of somebody else's hosted API.

The currently configured FOSSGIS public service is free to access under its use
policy: at most one request/second, no heavy usage, attribution and map correction
link, appropriate client identification. Its operators identify it as a test/demo
service and provide no availability commitment. The full German policy page
could not be read during this audit because its access-protection page denied
access; no unrestricted commercial permission is inferred from that failure.

For the final commercial application, use an appropriately hosted/contracted
routing service, or operate OSRM with suitable capacity. The actual cost is
hosting, preparation/update/storage and operation, or a provider subscription;
there is no universal OSRM hosting price. No purchase, commercial subscription,
public deployment or restart of the national VM routing build was authorized
or performed. Choosing production routing capacity remains a release prerequisite,
separate from the completed local feature implementation.

Sources verified 2026-10-26:

- [OSRM BSD license](https://github.com/Project-OSRM/osrm-backend/blob/master/LICENSE.TXT)
- [FOSSGIS routing usage policy](https://routing.openstreetmap.de/about.html)
- [Operator description of test/demo services](https://github.com/fossgis/openstreetmap.de/blob/main/content/nutzen/dienste-osm-de.md)
- [Operator guidance on intensive/commercial hosted service use](https://www.openstreetmap.de/faq/)
