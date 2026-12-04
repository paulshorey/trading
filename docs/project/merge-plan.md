# One project for both data sources: plan

**Proposed December 4, 2026. Not approved, and nothing here is implemented.** It answers
Paul's question of that date: should `trading` (one year of MBP-1) and `trading1s` (sixteen
years of OHLCV-1s) stay apart, and if not, how to join them. Measurements are from
`trading` at `08ffd5d` and `trading1s` at `dbd6195`; the commands are [at the end](#evidence).

## The answer

Join them, in this repository, as one engine that reads two sources. Develop **one
strategy in two layers**, not two strategies:

- **What to trade and how far** (direction, expected size of the move, when to stand
  aside) is learned from the sixteen years of bars, on many products.
- **When and how to enter and leave** (seconds) is developed on the MBP-1 year, where the
  book and the trades show what an order would have paid.

Neither source can carry a strategy alone, and each covers the other's gap:

| | OHLCV-1s, 2010 to 2026, 15 products | MBP-1, November 2025 to November 2026 |
| --- | --- | --- |
| Independent trade dates | about 4,000 a product | about 250 a product |
| A decision every second | yes | yes |
| Who traded (CVD, flow), the path inside a second | no | yes |
| Spread and book | no | yes, one level, no queue position |
| What a trade costs | assumed (one tick a side) | measured at the book shown |
| Can show a direction signal is real | yes | not with 250 dates |
| Can show the signal survives its costs | no | yes, for that year |

Bars are not coarse: both sources allow a decision every second. What bars lack is the
side of each trade, the order of prices inside a second, and the quotes.

Joining them does not find an edge. Neither project has one today ([what each has
found](#what-the-two-projects-have-found)). It makes three things possible that are not
possible now:

1. A model trained on bars from 2010 to 2022 is replayed on the MBP-1 year with fills at
   the real book. Those dates are out of sample for it.
2. The assumed cost of every sixteen-year result is replaced by one measured against the
   book, by product, hour and volatility.
3. Whether the book and CVD add anything becomes a measured comparison on the same rows.
   That comparison is the evidence for or against buying more MBP-1.

## One strategy, two layers

The process in [AGENTS.md](../../AGENTS.md) already has this shape: the slower timeframes
set the direction and the size of the move, the fast one times the entry.

**Layer 1, the decision model.** It reads only inputs that can be computed from bars, so
the same model runs on both sources. It is trained and chosen on the long history. This
stays the one trained model.

**Layer 2, entry and exit.** Given that layer 1 wants a position, it decides how to get
it: wait at the bid or cross the spread, for how long, and when to give up. It starts as
the rules the engine already has (limit orders that last a few seconds) and is measured as
the cost saved against entering at once. A year holds millions of such seconds, so this
layer does not need many years. If it is ever trained, the rule on one model's output
feeding another applies (earlier purged fold, model version).

Why this split and not one model on everything: a single model trained on sixteen years
in which the flow and book columns exist only in the last one would learn them from one
year and confuse them with the era. Why not two independent strategies: a strategy on the
MBP-1 year alone rests on 250 dates (the last metals bracket test here had an interval of
−0.099 to 0.034 around a correlation of −0.035), and a strategy on bars alone never meets
a real fill.

A first hypothesis, not a finding: `trading1s` measured a small, stable direction forecast
(rank correlation about 0.04 at 60 minutes) whose strongest decile earns 0.07 to 0.09
units before costs and loses them to the assumed cost of crossing the spread. Whether
resting orders can keep part of that spread, after the fills they miss and the fills that
go against them, can be asked only where there is a book.

## Design: two tiers of inputs

Every input, rule and model declares the tier it needs.

- **Bar tier.** Computed from one-second OHLCV by one implementation, fed by either the
  vendor's bars or bars taken from this project's `market.bar_1s` rows. Price, volume,
  indicators, swings and structure of price and RSI, the calendar. A model of this tier
  runs on any date of either source.
- **Tick tier.** Needs trades or quotes: CVD and flow, the path inside a second, spread,
  depth, and fills at the book. MBP-1 dates only. Of the 1,593 inputs the decision model
  reads here, about 430 need trades and 44 need the book (counted by name, so approximate).

A model records its tier with its identity; the engine refuses to give a model inputs of a
tier its data lacks. Tick-tier inputs are never filled with zeros on bar data: they are
absent.

**Where each tier is stored.** One year of six products fills 1,207 GB of PostgreSQL here
and the disk has 1.3 TB free, so the long history cannot go through this project's stage
tables. It stays in the file archives `trading1s` built (36 GB in all; 30 GB of it is the minute
panel for six products, 2010 to 2022), with per-second features built only for
product-periods a candidate needs. The MBP-1 year stays in PostgreSQL as it is.

## What is hard, and what the plan does about it

1. **The stored rows are tied to the bytes of 24 `strategy_core` modules and five runner
   files.** `trading1s` changed two of them (`kernels.py` gained a `reset` argument,
   `features.py` a unit `RSI_POINTS`) and refactored `catalog.py` and `source.py`. Taking
   those edits would mark all 1,207 GB stale. So this repository is the home, the code
   from `trading1s` arrives as new files, and the two real edits wait for one planned
   rebuild (decision 4 below).
2. **Two definitions of the same thing.** The bar path floors the ATR at one tick; this
   project floors it at the spread. Pivots there are confirmed on closes; here by the ATR
   zigzag. The bar tier keeps one definition (one-tick floor, available everywhere), the
   existing stage rows keep theirs, and step 3 lists every such pair and measures the
   difference before either is retired.
3. **The bars must be the same bars.** On GCZ6, August 28, 2026, both sources total
   239,512 contracts, in 33,853 traded seconds from the vendor and 33,851 here. Step 3
   explains every such difference over the whole shared year before a bar-tier model is
   trusted across sources.
4. **The two projects reserve different dates.** `trading1s` develops on 2010 to 2022,
   confirms once on 2023 to August 2026, and holds out everything from September 1, 2026.
   This project develops on November 7, 2025 to November 27, 2026 and has read outcomes
   through that date. One module must state both, and what a replay of a bar-trained model
   on the MBP-1 year counts as (decision 2 below).
5. **No shared git history.** `trading1s` began as a fresh commit, so this is a port in
   slices, each tested here, and its history stays readable in its own repository. A merge
   of unrelated histories was considered and rejected: it would land 160 commits and more
   than twenty conflicting files in one unreviewable change.

## Order of work

Each step is one or two pull requests, ends with something usable, and names how it is
checked. Steps 2 and 3 do not depend on each other and can run at the same time.

**0. Before any code.** Paul settles the [decisions](#decisions-for-paul). Run 16
finishes. `trading1s` merges its open inventory and dashboard plan
([trading1s#24](https://github.com/paulshorey/trading1s/pull/24)) and the fix that stops
the countdown to release times known only afterward. Then `trading1s` takes fixes only;
its studies may keep running.

**1. Shared ground.** No behaviour changes for existing runs.
- One periods module holding both sets of dates and the log of confirmation reads.
- The calendar generators (`trading1s/scripts/calendar/`) and their documents move here;
  `scripts/sync-reference-calendar.sh` is deleted.
- Migration 0020 here is `trading1s`'s `0020_native_structure` (0019 here already holds
  its 0019 and 0021).
- The OHLCV-1s archive (14 GB) and the research files (36 GB) move under `data/`, with
  their checksums verified after the move.
- Done when: this project's suite passes unchanged, `research ingest plan` still reports
  every contract current, and the calendar edition is unchanged.

**2. The signal explorer.** The piece asked for first.
- 2a. Port the chart engine (`lib/research-charts/timechart`), the explorer
  (`apps/research-web/src/signals`), and the API with the readers it needs. It reads the
  moved file archives as it does today. Done when its API answers match `trading1s` byte
  for byte on the sessions its guide names (GC, November 24, 2021 at five bucket sizes).
- 2b. A second data provider behind the same API that reads this project's stored rows, so
  the MBP-1 year is drawn with what bars cannot show: CVD and its swings, spread, depth,
  and the decision model's runs and trades. Done when a session of the shared year can be
  opened from either source and the candles agree.
- The six further explorer steps of the dashboard plan then continue here.

**3. One bar tier for both sources.**
- Port the bar path (`native_windows`, `native_indicators`, `native_pivots`, the delivery
  features and decision structure, their archives) and the research panel and studies,
  with their tests.
- Add a reader that hands `market.bar_1s` rows to the bar path as OHLCV.
- Parity over the shared year, for every product in both archives: vendor bars against
  bars from MBP-1, then bar-tier features from each. Every difference is explained or
  fixed.
- A table of every input both paths compute under different definitions, with the
  measured difference.
- Done when a bar-tier feature file for a shared date is identical from either source.

**4. Two ways to fill an order, one order interface.** The book fills of `execution.py`
and the assumed fills of `bar_simulator.py` take the same orders.
- Calibration on the shared year: the same orders through both, and the gap in ticks by
  product, hour and volatility, with intervals from resampled trade dates.
- The measured cost model replaces "one adverse tick a side" in the panel studies, and the
  sixteen-year results that depend on it are run again.
- Done when a frozen bar-tier policy can be replayed on an MBP-1 date with book fills, and
  `research verify` passes for it whole-session against second by second.

**5. The research loop on the joined project.** This is the work the merge exists for.
1. Screen inputs and choose a bar-tier candidate on 2010 to 2022 (the panel, declared
   screens, every variant counted).
2. Freeze it. Build its per-second features for its products. Read the confirmation
   period once: bars with the calibrated costs for 2023 on, and book fills for the shared
   year.
3. Develop layer 2 on the MBP-1 year against that frozen candidate.
4. Compare the candidate with and without tick-tier inputs on the same MBP-1 rows, first
   on targets that already show skill: the volatility forecast (R² 0.70 on bars) and the
   one-minute reversal, which bars cannot tell from the last trade bouncing between bid and
   ask and the book can.
5. Report buys and sells apart, by product, with the number of trade dates.

**6. Retire the second project.** Results and guides of `trading1s` move into
`docs/project/` labelled by source. Its repository is archived read-only, its entry leaves
`~/git/local-dev/config.json`, and its 4 GB database is dropped only after Paul says so.

## Decisions for Paul

1. **The home.** This repository, for the reason in "what is hard" item 1. The other
   direction is possible and costs a rebuild of the stored rows.
2. **The dates.** Proposed: bar-tier work keeps `trading1s`'s three periods. A replay of a
   frozen bar-tier candidate on the MBP-1 year is part of its one confirmation read and is
   logged. Tick-tier work keeps this project's period; because it has already read
   outcomes through November 27, 2026, anything using tick-tier inputs gets its final
   judgment only on dates collected after that.
3. **Two layers.** Layer 2 starts as rules, so the decision model stays the one trained
   model. Say if layer 2 may later be trained.
4. **One rebuild or none.** Either the two edits to hashed modules land together in one
   planned rebuild of the stored rows, or the bar path keeps its own copies of those two
   helpers and nothing is rebuilt. Proposed: own copies now, fold them in at the next
   rebuild that happens for another reason.
5. **The ATR floor of the bar tier.** One tick, as in `trading1s`, because a spread is not
   known on bars.

## What would change this plan

- If step 3 cannot make the bars from the two sources agree, a bar-tier model cannot move
  between them, and the projects are better left apart with only the calendar and the
  explorer shared.
- If step 4 finds the assumed costs were too low by a wide margin, the leads recorded on
  bars shrink, and step 5 starts from the cost model, not from the leads.

## What the two projects have found

**`trading1s`** ([its research guide](https://github.com/paulshorey/trading1s/blob/main/docs/project/research-loop.md)),
six products, 2010 to 2022, minute rows, no fills modelled:
- The next hour's volatility is forecast with R² 0.70, against 0.49 for the time of day.
- Recent moves reverse, weakly. The 60-minute direction forecast has a rank correlation of
  0.043 to 0.048 and its strongest decile loses 0.040 to 0.052 units after assumed costs.
- A trend rule filtered by a model passed its screen on NQ only and then failed a declared
  robustness check.
- Assumed round-trip cost is a third to more than all of a typical five-minute move, and a
  tenth to a third of a 60-minute one.

**This project** ([results](results.md)), one year: staying flat is still the benchmark;
no added input group has shown a detectable gain; entering at a swing candidate loses about one
spread.

## Evidence

- Identical code: `cmp` on each file under `lib/strategy-core/src/strategy_core` and
  `apps/backtest-runner/src/backtest_runner` of the two checkouts. 28 of 34 shared core
  modules and 6 of 17 shared runner modules are identical. `trading1s` adds 13 core and 26
  runner modules; this project adds 4 and 3.
- Hashed modules: the union of every stage's `MODULES`, and `SOURCE_FILES`,
  `SCAN_FILES` and the codec in `ingest.py`.
- The shared day: `uv run research audit-day GC GCZ6 2026-08-28` in `trading1s`, and the
  count of rows with volume and their sum in `market.bar_1s` for the same UTC day here.
- Sizes: `pg_database_size` of `trading` (1,207 GB) and `trading1s` (4.1 GB); `du` of
  `trading1s/data` (14 GB archive, 36 GB research files).
- Input counts by tier: the feature names of dataset `227658347448e528`, matched by name.
