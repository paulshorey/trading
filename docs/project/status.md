# Status

Updated December 2, 2026. Read [AGENTS.md](../../AGENTS.md) first: the goal, the six-step
process, and the rules. This page says where the work stands, what is next, and how to work
here. Rewrite it at the end of each session; it is not a history.

| To know | Read |
| --- | --- |
| The plan, the decisions in force, how a result is judged | [roadmap.md](roadmap.md) |
| What every experiment found | [results.md](results.md) |
| What was built and when | [build-log.md](build-log.md) |
| The data files and how they become stored rows | [ingestion.md](ingestion.md) |
| Stages, tiers, units, warm-up | [feature-pipeline.md](feature-pipeline.md) |
| Swings and structure | [pivot-structure-design.md](pivot-structure-design.md), [series-structure-spec.md](series-structure-spec.md) |
| The engine, timing, simulated orders | [engine.md](engine.md) |
| The decision model | [yardstick-spec.md](yardstick-spec.md) |
| Sessions, event times and their model inputs | [reference-calendar.md](reference-calendar.md) |

## Where the work stands

**Every step of the process has code that runs end to end.** Base rows, windows and
indicators on three timeframes, rule-based swings of price, RSI, and CVD, an engine that
takes a decision every second, and a first decision model fitted walk-forward and replayed
in that engine ([state of each step](roadmap.md#the-process-and-where-it-stands)).

**Staying flat is the benchmark.** Earlier GC/SI experiments found slight predictability
one minute ahead. Extending the metals-only minute-end bracket test through November
gave a raw rank correlation of −0.035 across 146 dates, with a 95% interval of −0.099 to
0.034. The calibrated forecast was nonzero on 99,149 September–November decisions and
had higher squared error than a flat forecast over that period. Portfolio replay remains pending.
[Research results](results.md#does-extending-the-metals-control-through-november-reveal-bracket-skill)

## Next

Finish development run 16, the [six-product experiment](six-product-experiment.md) for
step 6. Across all six products, the coverage audit counted 10,650,162 eligible ten-second
rows with known bracket outcomes across 1,413 warm product-sessions, including 54 flagged
sessions whose rows were ineligible. Coverage spans training and scoring dates from December
31, 2025 to November 27, 2026. See `coverage-decisions.json` in
`~/tmp_trading/six-product.uSvJBP/`.

At the December 1 machine restart, the metals minute-end bracket forecasts and the pooled
minute-end bracket fits through September were saved. The standard command starts a fresh run. A stopped run can now resume with
`uv run research six-product --resume-run 16` from its original artifact directory.
The local recovery at `~/tmp_trading/recover16.tf6IAH/run.sh` verifies the original source and
dataset identity, reuses the saved models, and logs progress in `progress.log`. After all
forecasts are available, it validates the complete report before recording it in `research.run` 16.
Finish the pooled and offset bracket comparisons and all one-minute comparisons, including the
metals control, before choosing shared-portfolio replay, entry-book research, or new directional
inputs. Final evaluation uses newly collected dates after freezing the model and policy.

Steps 5 and 6 can be inspected while the fit runs. The
[decision replay and input specification](decision-replay.md) describes the six-product
chart audit, the opt-in swing-agreement comparison, and the format for historical event
revisions. Run 18 exercised all 24 agreement inputs on six GC sessions, with two scored
dates. The event history is being collected separately. The full development comparison
and after-cost test remain open.

The [reference calendar](reference-calendar.md) of `trading1s` is copied here (steps 1 and
6): sessions, 127 kinds of event since 2010 and contract dates, stored as an edition in
`market.calendar_*`. `--calendar` gives every decision the time since and until each kind
of event. Its [comparison](reference-calendar.md#the-test-frozen-before-its-run) is frozen
and not run: start it when run 16 has finished. Every archive session agrees with the
reference; June 18, 2027 does not and must be settled before that date is ingested.

## Open questions for Paul

1. **Session quality.** A flagged session is ineligible for entries (decision 23); whether
   its rows also stay out of indicator history is open.
2. **The live contract** (full-size or micro), which sets the cost model. Until it is
   chosen, results are reported at both.
3. **The largest loss from a peak** that would make a policy unacceptable. The daily limit
   is a percentage (decision 36); a drawdown limit is not set.

## Open items

Smaller than a build-order item, or waiting for one.

- **The current pullback over the frozen threshold** as its own feature beside `progress`
  (the deepest pullback). It needs the swing stages rebuilt; do it with the comparison codes.
- **The horizon map with all 1,458 features** was not rerun: it takes over two hours. Run
  `uv run research yardstick GC SI` from a terminal.
- **The sliding-clock control:** the same policy deciding at minute ends and at every
  second, with the first policy that is not flat.
- **The candidate summary assumes market entries** (`service.backtest`); it is not a
  passive strategy's execution. Use the limit path, or label the summary.
- **Floor the daily ATR at the spread** (`day_range_ratio`, `day_high_dist`,
  `day_low_dist` in `vol_*`). No row is affected today; make it with the next rebuild.
- **Runs and trades in PostgreSQL:** backtest runs are still `data/runs/*.json`; the UI
  reads those.
- **A data audit command:** the checks made by hand on new files (decode, record types,
  receive order, tick sizes, crossed books, flags) as one command, before more products.
- **Contract definitions** are not downloaded (free; the job needs the account owner).
- **Backtests recompute their warm-up** from the files instead of reading stored rows:
  about a third of a year-long run.
- **Return the database's dead space:** 375 GB on disk after rebuilds; `VACUUM FULL` one
  partition at a time.
- **CI:** the GitHub Actions warn about Node 20.
- **Later:** paper sessions on the live feed, restart from checkpoints, a broker adapter.

## How to work here

- **Decisions.** Paul decides fundamental choices and wants them explained in plain words
  first. Derived technical details are decided and reported, not asked.
- **Paul's view of price data:** windows, not candles. The high and low path matters; open,
  close, and wick shapes are not signals.
- **Experiments.** Write the question, the rows, the baseline, and the rule for success into
  a spec before the run. Record every variant in [results.md](results.md), successful or
  not, with the number of independent trade dates it rests on.
- **Stored rows equal live rows.** A backtest warms each contract for the stored lead and
  computes exactly the stored rows. `research verify` checks whole-session against
  second-by-second.
- **A stage's source files are its identity.** Editing a file in a stage's `MODULES`, even
  a comment, makes that stage and every stage reading it stale, and stale stages need a
  rebuild. Run `uv run research ingest plan GC SI` before merging such an edit.
- **A variant's name never changes meaning.** A changed definition gets a new name; the old
  one is retired.
- **The database** is local and can be rebuilt from the files. Apply migrations and run
  ingest without asking; ask before dropping tables or deleting rows
  ([rules](../../AGENTS.md#local-database-agents-may-write-to-it)).
- **Real-data checks in a worktree** need the primary checkout's ignored `data/` folder.
- **Never print full process command lines on this Mac:** some carry secrets.

## Run it

```sh
pnpm deps:install && pnpm dev            # UI http://127.0.0.1:4400
uv run research catalog --verify         # DBN files against their checksums
uv run research db migrate               # schema migrations
uv run research ingest plan GC SI        # what would be stored; then: run GC SI, status
uv run research backtest apps/backtest-runner/examples/gc.json
uv run research verify apps/backtest-runner/examples/gc-day.json
uv run research yardstick GC SI          # dataset, walk-forward fit, report (about an hour)
uv run research calendar check           # the reference calendar; also: sessions, events, compare, load
pnpm lint && pnpm test:fast && pnpm build   # pnpm test runs the slow tests too
```

Ingestion, its failures, and adding files: [ingestion.md](ingestion.md).

## This machine

- **Data:** 15 MBP-1 products on disk through November 29, 2026. The
  [archive inventory](ingestion.md#the-data-on-this-machine) gives dates by product.
- **Database:** local PostgreSQL 18 (Homebrew). Use `uv run research ingest status` for
  stored contract-sessions and `uv run research ingest plan PRODUCT` for pending work.
- **Baseline:** `~/tmp_trading/fingerprint-series.txt` has 1,020 lines. A rebuild by the
  same code must reproduce it.
- **Model runs:** `research.run`. The historical control is in `data/models/yardstick/run-13/`.
  The six-product models and forecasts are in `data/models/six-product/run-<id>/`.
- **Services:** UI on 4400 and API on 4401 under `~/git/local-dev`.
- `DATABENTO_API_KEY` is exported by `~/.secrets.sh`; the code does not use it yet.

## Setting up another machine

Nothing in the database or derived `data/` folders needs to be copied: every row and
artifact can be rebuilt from the git repository and `data/databento/`. See
[README.md](../../README.md#fresh-machine-regenerating-derived-data) for the full
regeneration sequence (including `research calendar load`, optional `research clocks`,
ingesting products, and regenerating `data/research/`, `data/models/`, `data/runs/`, and
`research.run`).

1. **Copy** the repository (or clone from GitHub), `data/databento/` (keep each job folder
   unchanged), and the shared agent configuration. Optionally generate and copy a fresh
   baseline fingerprint from the old database with `scripts/db-fingerprint.sh`.
2. **Install** PostgreSQL 18, uv, and pnpm; `pnpm deps:install`; apply the bulk-load server
   settings ([storage](../../lib/db-research/README.md#local-setup)).
3. **Build:**

   ```sh
   psql -d postgres -c "CREATE ROLE trading LOGIN CREATEDB"
   psql -d postgres -c "CREATE DATABASE trading OWNER trading"
   uv run research catalog --verify
   uv run research db migrate
   uv run research db register
   uv run research calendar load
   mkdir -p "$HOME/tmp_trading"
   trading_ingest_output=$(mktemp -d "$HOME/tmp_trading/ingest.XXXXXX") &&
     caffeinate -i uv run research ingest run GC SI 2> "$trading_ingest_output/ingest.log"
   uv run research ingest plan GC SI     # every contract `current`
   ```

   To ingest all 10 configured products with DBN archives, pass
   `CL ES GC NG NQ PL RB RTY SI YM` to `research ingest run`. Regenerate `data/research/`,
   `data/models/`, `data/runs/`, and `research.run` with `research yardstick`, `policy`,
   `six-product`, `backtest`, and `decision-replay` as needed.

4. **Compare with a baseline (if captured)** in the same shell as the ingest command:

   ```sh
   scripts/db-fingerprint.sh > "${trading_ingest_output:?Run step 3 in this shell}/fingerprint.txt" &&
     diff "$HOME/tmp_trading/fingerprint-series.txt" "$trading_ingest_output/fingerprint.txt"
   ```

   Row counts and integer columns must match. If a float column differs, find out by how
   much before going on.
5. **Check:** `pnpm lint && pnpm test && pnpm build` and `research verify`.
