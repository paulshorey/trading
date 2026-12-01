# Six-product development experiment

Frozen December 1, 2026, before fitting the expanded development period. Step 6 tests
GC/SI, NQ/RTY and CL/NG with one model and each product's own features.

Use the full archive from November 7, 2025 through the last complete trade date,
November 27, 2026. Warm each underlying contract before taking decision rows. The first
37 sessions per product are cold. Train on all earlier eligible dates, purge the last
previous trade date across products, and score May through November 2026 month by month.
Warm sessions through April supply initial training. The original control uses January 2
through August 31 and scores May through August. September onward in this archive is
development data. Final evaluation uses newly collected, unexamined dates after the
model, policy, costs and success criterion are frozen.

1. Refit run 13 from its saved source revision and cache. Compare row forecasts.
2. Verify rolls, tick economics, spread, flagged sessions, warm-up, clocks and engine
   feature parity before fitting. Count exclusions by product.
3. Fit GC/SI and all six at minute ends, with identical features, folds and targets.
   Score both on the same decisions, pooled and by product and family.
4. At the five intermediate ten-second ends, score the frozen minute-end fit. Then fit
   all six offsets and compare on those same rows. Always use the latest completed slow
   row and its actual age, including the preceding session at the reopen.
5. Report bracket and one-minute rank correlations and paired differences over pooled
   rows, with 95% intervals resampling whole trade dates together across products.
   Report actual eligible dates, calibration against flat, cost-clearing buys and sells
   and all tried variants. Horizon choice precedes policy testing.

Positive bracket skill (lower interval bound above zero) and calibrated signals
clearing costs across families lead to shared-portfolio replay under base and stressed
execution. Improvement confined to one minute leads to entry-book research. Without
reliable improvement, retain flat and test structure agreement and scheduled news
separately. No product identity or partner signals enter this baseline.

Run `uv run research six-product` from the checkout holding the DBN archive. The run
records its variant definitions and input fingerprint in PostgreSQL. It caches ten-second
decision rows per product and session, maps features and fold inputs on disk, and saves
monthly models and forecasts below `data/models/six-product/`. Run
`uv run research six-product --report-run RUN_ID` to recompute diagnostics from saved
forecasts without refitting, including after an interrupted report. Each target needs all
three variants' forecasts. The report names missing forecasts when it covers only one
target. The GC/SI control slice reports May–August, September–November, and May–November
at minute ends.

For the original control, use run 13's cached dataset `982f0813b2b297b7` at source revision
`4d387ced` with `uv run research yardstick GC SI --start 2026-01-02 --end 2026-08-31`.
The current revision defaults to the expanded dates. Passing the historical dates on the
current revision uses the updated clock features.

The raw trees use a fixed minimum leaf size in rows. With six offsets, a leaf can cover a
smaller share of trade dates. The calibrated coarse tree scales its minimum leaf size by
training rows per date.

Energy uses 09:00 New York time as a reference on regular sessions, following the former
pit opening time for CL and NG. Open-outcry futures trading for both ended in July 2015.
The normal active-market settlement window is 14:28–14:30. Abbreviated-session local
reference times remain missing. Shared Globex and other scheduled events use their own
calendars. The energy rules cover the verified archive. Verify and extend their effective
dates before prospective evaluation. [Historical NYMEX floor hours](https://www.cmegroup.com/media-room/press-releases/2006/12/14/nymex_to_expand_floortradinghoursforenergycontracts.html),
[NYMEX notice on the floor closure and settlement](https://www.cmegroup.com/market-regulation/files/15-213.pdf).

## Data readiness on December 1

The development selection found 37 cold sessions per product. Among subsequent warm
sessions, nine per product touch flagged files and their decisions are ineligible.

| Product | Warm sessions | First warm date | Minimum tick | USD per tick |
| --- | ---: | --- | ---: | ---: |
| GC | 235 | 2026-01-02 | 0.10 | 10 |
| SI | 235 | 2026-01-02 | 0.005 | 25 |
| NQ | 236 | 2026-01-02 | 0.25 | 5 |
| RTY | 236 | 2026-01-02 | 0.10 | 5 |
| CL | 236 | 2025-12-31 | 0.01 | 10 |
| NG | 235 | 2026-01-02 | 0.001 | 10 |

On May 4, 2026, each product yielded 1,380 minute ends, including 1,314 eligible
decisions with known bracket outcomes. Full-period exclusion counts come from the run.

The [run 13 refit](results.md#do-the-clock-and-session-inputs-add-skill) reproduced every
saved tree forecast on the original revision. On January 2, 2026, all 20,356 stored
feature values per product matched the engine across the first 14 ten-second decision ends,
including the slow row carried across the session break. Separate calendar tests checked
energy reference and settlement times in summer and winter and their absence on the
shortened November 27 session. The pinned CL and NG calendars have identical open and close
times on all 273 session dates in the development interval. On all 38 warm front-contract
rolls, the slower row from the new front contract was available at the reopen and all five
intermediate decisions read its correct age.

The GC day engine check compared a whole-session run with second-by-second replay on
August 31, 2026 for GCZ6. All features matched across 82,800 seconds, and all 18 trades
matched.
