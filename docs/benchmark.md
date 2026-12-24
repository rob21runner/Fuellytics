# Import benchmark — 25 October 2026

All national replays used the same saved 28,772,117-byte official GeoJSON export.
Anaconda **Fuellytics**, Python 3.12, SQLAlchemy 2.0.40. Old runs use a temporary
local SQLite file; new runs use PostgreSQL 17 in the running RobCore clean VM,
through SSH and the least-privileged runtime role. These are local development
measurements, not production hardware results or p95 estimates.

| Run | Import seconds | SQL statements | SELECTs | Stations | Price observations | Ruptures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, synthetic 1,000 stations | 3.1521 | 15,002 | 7,000 | 1,000 | 6,000 | 1,000 |
| Original, national, clean SQLite | 47.3310 | 105,366 | 40,320 | 9,812 | 30,508 | 24,724 |
| Bulk, national, first PostgreSQL import | 30.0448 | 257 | 5 | 9,812 | 30,508 | 24,724 |
| Bulk, unchanged national replay, final code | 31.8867 | 195 | 5 | 9,812 | 30,508 | 24,724 |

HTTP download measured separately: **1.021 seconds**. Recap generation and
optional notifications are excluded from every import timing. The new total
includes data normalization, audit writes, advisory locking and commit;
first-run download plus import is approximately 31.07 seconds. Final database
work was 29,785 ms and normalization 912 ms. `source_updated_at` in this snapshot
was 2026-10-25 10:38:24 UTC (price timestamp watermark).

The national replay reduces SQL statement count by **99.81%** compared with the
original national run. New SELECTs comprise three data reads plus advisory lock
acquisition/release. Batches grow with row count; SELECT count does not.
The runtime meets the <60-second target in this environment. The <20-second
stretch target is not reached. Different database engines and network paths
mean the elapsed-time comparison is not a controlled engine-independent result.
The previously reported roughly 30-minute refresh was not reproduced here;
it must not be presented as a measured baseline or as a claimed 60x speedup.

First-run history counter output was incorrectly zero due to psycopg rowcount
semantics. Row verification confirmed all **30,508** observations were inserted.
The final implementation uses returned insert IDs for an accurate count; tests
verify initial inserts and unchanged replays. Raw first-run output is retained
in `benchmarks/national-current.json` with this limitation documented here.

After repeated imports, PostgreSQL contains 9,812 stations, 58,872 current-fuel
rows (six per station), 30,508 price-history rows, and 24,724 rupture rows.
Final replay inserted **zero** price-history rows, added no rupture rows, and
rejected zero station records. The archived SQLite database remains untouched.
Its 669 analytics records were copied into PostgreSQL using the migration role;
an earlier attempt with the runtime correctly failed on sequence-reset privilege
and rolled back. Runtime privileges were not expanded to accommodate this.

Source checks (`benchmarks/source-audit.json`):

- 19,356 definitive rupture records and 5,368 temporary rupture records.
- Six fuel prices remain present during a rupture; rupture takes precedence.
- 3,646 station/fuel combinations have neither price nor rupture. They remain
  unavailable rather than receiving an invented price/status.
- No duplicate station IDs, [0, 0] coordinate pairs, mismatched price/timestamp
  pairs, or fuels listed available without a price in this export.

Validation: **14 PostgreSQL tests passed**, including idempotent station/current
upserts, immutable history, active and completed rupture deduplication,
closure/replacement, malformed record isolation, rollback/audit, advisory lock
contention, legacy map/history responses, migration roundtrip, enrichment
preservation, recap availability, health and absence of import/scheduler/DDL at HTTP module import.
The local SQLite suite passes 13 tests and skips the PostgreSQL advisory-lock
test. Runtime grants and existing public pages are smoke-checked separately.

At the time of this Milestones 0–2 measurement, the map's N+1 query was unchanged.
The subsequent [Milestone 3 report](station-api.md) documents its replacement and
concurrent-read verification. No frontend redesign performance claims are made.
Reproduction commands and deployment/rollback steps: [data-path.md](data-path.md).
