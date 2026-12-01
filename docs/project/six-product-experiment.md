# Six-product development experiment

Frozen December 1, 2026, before fitting the expanded development period. Step 6 tests
GC/SI, NQ/RTY and CL/NG with one model and each product's own features.

Use the full archive from November 7, 2025 through the last complete trade date,
November 27, 2026. Warm each underlying contract before taking decision rows. The first
37 sessions per product are cold. Train on all earlier eligible dates, purge the last
previous trade date across products, and score May through November 2026 month by month.
January through April supply initial training. The original control uses January 2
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
monthly models and forecasts below `data/models/six-product/`. For the historical
control use run 13's cached dataset 982f0813b2b297b7 at revision 4d387ced.

Energy uses a dated NYMEX 09:00 New York floor reference and the normal active-market
14:28–14:30 settlement window on regular sessions. Abbreviated-session local reference
times remain missing. Shared Globex and other scheduled events use their own calendars.
Sources: [NYMEX reference hours](https://www.cmegroup.com/trading/files/WTI-Fact-Card.pdf)
and [NYMEX energy settlement](https://www.cmegroup.com/trading/energy/files/NYMEX_Energy_Futures_Daily_Settlement_Procedure.pdf).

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
