# Stations without current upstream prices

On 2026-10-26, Total Ventabren (government ID 13122001) was present in both
the official ODS feed and the government's `instantane_ruptures` XML snapshot,
but had no price observations. E10, Gazole and SP98 had no current price or
explicit rupture. E85, GPLc and SP95 had definitive ruptures.

The expanded official XML audit confirms that the daily archives for October
23, 24 and 25 still contained E10/SP98 at 1.99 EUR and Gazole at 2.25 EUR,
all dated October 23. Both live XML snapshots on October 26 contained no prices
and no closure record or new rupture for those three fuels. October 26's daily
archive endpoint returned HTML instead of a ZIP and was recorded as unavailable.
Thus the prices disappeared upstream after the last available daily snapshot;
the reason is not supplied, and neither a closure nor a three-day expiry rule
can be inferred. PostgreSQL history agrees with the October 23 prices.
See `benchmarks/ventabren-source-audit.json` and `scripts/audit_ventabren_source.py`.

The previous importer treated missing prices as non-distribution, causing the
map to hide this station. Missing observations alone cannot establish closure,
stock-out or discontinuation.

The importer now preserves known offerings when price observations disappear.
It also repairs earlier affected rows using one bulk history lookup, independent
of station count. Current price and timestamp remain null, availability stays
false, and `availability_state` is `unknown`. Explicit definitive ruptures still
exclude the fuel, and fuels with no evidence of prior sales remain excluded.
No synthetic price history or rupture is created.

At the user's request, "Masquer les ruptures" now also hides stations whose
selected fuel has no current price/availability. Disable the filter to show them.
They have neutral markers with a dash and question mark. The station panel
separately labels the historical price as "Dernier prix connu". This price is
never presented as a valid current observation. At the user's request, the
"Coût réel" calculator can use it as an explicitly dated historical assumption,
with estimated costs/savings and a warning that pump prices may have changed.
Current prices, availability and history in PostgreSQL are not modified. Actual
ruptures and fuels not sold remain excluded. If no usable historical price exists,
the calculator compares eligible neighbors and excludes the unpriced station.
Empty candidate sets explain that the radius should be widened. Navigation
remains available; "Y aller" directly opens the GPS app chooser, with no extra
arrow button.

Freshness of the source observation remains separate from absence of a price.
A newly observed unknown state is not labelled old information merely because
there is no price timestamp. The default sync freshness threshold is now one
hour, allowing a margin for the local thirty-minute refresh schedule.

Verification: importer/API tests cover loss, repeated loss, recovery of earlier
incorrect flags, definitive rupture precedence, never-offered fuels, immutable
history and the fixed four-read recovery path. `scripts/verify_missing_price_ui.cjs`
checks the real PostgreSQL station on desktop and mobile; results are stored in
`benchmarks/missing-price-ui.json`. The first corrected scheduled import processed
9,821 stations, 30,413 price observations and zero malformed records in 41.24 s
(30.229 s database phase). Existing manual coordinates were preserved.

The source is a complete snapshot with no supported ordering guarantee for
changed records. Scanning only the first/latest-priced records would miss
changes to availability and disappearance of price observations.
