# Backtesting and trading bot development platform

A developer platform for building, testing, and running short-horizon futures
strategies and the machine-learning models behind them. It prototypes with CME GC
(gold) and SI (silver), the proof of concept; other products are added later.

The engine reads Databento MBP-1 trades and best-quote changes. In the baseline strategy, a rolling
`1h@1m` candle (the last 60 one-minute rows, every minute) sets the direction bias; a
rolling `1m@1s` candle (the last 60 one-second rows, every second) times entries.
Windows count rows of scheduled trading time through an index counter on every row,
never clock time, so closures never break them. A bracket sized in ATRs
exits within minutes. Every feature is normalized: basis points, ATR multiples,
ratios, oscillators, or time. The same engine runs whole-session backtests and
second-by-second historical rehearsals. A live feed and broker adapter are planned.

The goal is a trained model that makes the trading decisions from layers of signals on
several timeframes: indicators, the swing structure of price and of its derivatives, and
whether they agree ([goal and process](AGENTS.md#goal)). The
[roadmap](docs/project/roadmap.md#the-process-and-where-it-stands) shows which steps are
built, what the results so far show, and the build order.

## Workspace

| Path                   | Purpose                                                                     |
| ---------------------- | --------------------------------------------------------------------------- |
| `lib/strategy-core`    | Base bars, rolling windows, features, strategies, execution, engine, labels |
| `apps/backtest-runner` | Databento catalog and source, calendars, runs, CLI (`research`), local API  |
| `apps/research-web`    | Run setup, results, and the second-by-second trade inspector                |
| `lib/research-charts`  | Reusable chart components                                                   |
| `lib/db-research`      | PostgreSQL migrations and storage design (local database `trading`)         |
| `data/`                | Permanent Databento archive (`data/databento/`); derived runs, datasets, and models (all gitignored) |

`archive/` is reference-only, excluded from active builds and deployments.

## Run locally

Requirements: Node 20+, pnpm 10.28.1, [uv](https://docs.astral.sh/uv/) 0.13+ (it
installs Python 3.13 from `.python-version`), and PostgreSQL 18 for stored data.

```sh
pnpm deps:install    # pnpm install --frozen-lockfile && uv sync --frozen
pnpm dev             # research UI at http://127.0.0.1:4400, API on 8001
uv run research db migrate   # local database `trading`; setup in lib/db-research
```

```sh
uv run research catalog                                              # data on disk
uv run research backtest apps/backtest-runner/examples/gc-day.json
uv run research verify apps/backtest-runner/examples/gc-day.json # live path = backtest
uv run research rehearse apps/backtest-runner/examples/gc-day.json --speed 60
uv run research ingest plan GC SI    # stored one-second rows; one series per product
pnpm lint && pnpm test && pnpm build
```

Databento MBP-1 files live in the gitignored `data/databento/mbp-1/` directory.
The [archive inventory](docs/project/ingestion.md#the-data-on-this-machine) lists the
products, date coverage, and verification.

## Fresh machine: regenerating derived data

Install Homebrew and the Node, pnpm, and uv versions listed under
[Run locally](#run-locally), and run all commands from the repository root. Only the git
repository and `data/databento/` (with each job folder unchanged) need to be copied to a
new machine. Local tool directories (`.venv/`, `node_modules/`), stored market rows and
calendars in the `trading` PostgreSQL database, and derived outputs (`data/runs/`,
`data/research/`, `data/models/`, `research.run`) are regenerated from scratch in this
order (research commands create fresh runs and artifacts rather than restoring historical
run IDs):

1. **Install dependencies** (recreates `.venv/` and `node_modules/`):

   ```sh
   pnpm deps:install
   ```

2. **Install and start PostgreSQL 18, and create the `trading` role and database**
   (optional bulk-load `ALTER SYSTEM` tuning in
   [lib/db-research/README.md](lib/db-research/README.md#local-setup) speeds up multi-hour
   ingests without affecting correctness):

   ```sh
   brew install postgresql@18
   export PATH="$(brew --prefix postgresql@18)/bin:$PATH"
   brew services start postgresql@18
   psql -d postgres -c "CREATE ROLE trading LOGIN CREATEDB"
   psql -d postgres -c "CREATE DATABASE trading OWNER trading"
   ```

3. **Verify the DBN archive, migrate the schema, register files, and load calendars**:

   ```sh
   uv run research catalog --verify
   ```

   `catalog --verify` prints a JSON report and exits `0` even when files fail checks.
   Before registering files, confirm `failures` is empty and `missing_from_disk` is `0`.
   Run `uv run research catalog` and compare the 10 configured products' dates against the
   [archive inventory](docs/project/ingestion.md#the-data-on-this-machine) (the five
   currency products appear under `unconfigured_parents` without date ranges). Because
   catalog verification checks only discovered, selected files, confirm the complete
   job-folder inventory against the source archive separately, including overlapping jobs
   and the RB/NG extracts. Restore any missing or damaged job folders and rerun
   verification before continuing, then migrate the schema, register files, and load the
   reference calendar (`market.calendar_*` from `lib/strategy-core` CSVs):

   ```sh
   uv run research db migrate
   uv run research db register
   uv run research calendar load
   ```

   Optionally materialize dated venue clocks (`market.clock_rule` and
   `market.clock_occurrence`):

   ```sh
   uv run research clocks CL ES GC NG NQ PL RTY SI YM --start 2025-11-01 --end 2026-12-31
   ```

4. **Rebuild stored market tables** (bars, candles, stats, volatility, swings, rolls):

   The raw archive and derived tables require substantial disk space (see the
   [archive inventory](docs/project/ingestion.md#the-data-on-this-machine) and
   [build costs](docs/project/ingestion.md#what-a-build-costs) for measured sizes).

   ```sh
   mkdir -p "$HOME/tmp_trading"
   trading_ingest_output=$(mktemp -d "$HOME/tmp_trading/ingest.XXXXXX") &&
     caffeinate -i uv run research ingest run GC SI 2> "$trading_ingest_output/ingest.log"
   ```

   To ingest all 10 configured products with DBN archives instead, replace `GC SI` with
   `CL ES GC NG NQ PL RB RTY SI YM`. Inspect the printed ingest JSON even when the command
   exits `0`: require `"status": "done"`, or a no-op retry with `"run_id": null` and empty
   `"results"`. If `status` is `partial` or `failed`, or if an ingest is interrupted,
   inspect `"$trading_ingest_output/ingest.log"`, resolve the cause, and repeat the entire
   ingest block above (including `mktemp -d` so earlier logs are preserved; see
   [ingestion troubleshooting](docs/project/ingestion.md#troubleshooting)). Then verify
   with the exact same product list and check continuous-series coverage:

   ```sh
   uv run research ingest plan GC SI
   uv run research ingest status
   ```

   Pass the same product list to `research ingest plan` as to `research ingest run`.
   Confirm every expected contract reports `current` and `todo_sessions` is `0`, and
   investigate any `unresolved_sessions` against archive coverage. In `research ingest
   status`, confirm `continuous` contains each requested product with `stored_sessions`
   equal to `front_sessions`, `missing` empty, and `front_sessions` matching the plan.

5. **Generate fresh optional derived folders and `research.run` entries as needed**:

   | Artifact / table | Command |
   | --- | --- |
   | `data/research/yardstick/`, `data/models/yardstick/run-<id>/`, and `research.run` | `uv run research yardstick GC SI` |
   | Policy replay recorded in `research.run` | `uv run research policy <MODEL_RUN_ID> GC SI` *(replace `<MODEL_RUN_ID>` with the integer `run_id` printed by a completed `research yardstick` run)* |
   | `data/research/yardstick/ten-second/`, `data/models/six-product/run-<id>/`, and `research.run` | `uv run research six-product` *(requires `GC SI NQ RTY CL NG` ingested)* |
   | `data/runs/*.json` (for the web UI) | `uv run research backtest apps/backtest-runner/examples/gc-day.json` |
   | `data/research/decision-replay/` HTML | `mkdir -p data/research/decision-replay && uv run research decision-replay data/research/decision-replay/out.html` *(requires `GC SI NQ RTY CL NG` ingested)* |

   These commands create fresh research runs and model artifacts rather than restoring
   prior historical run IDs or experiment records. Because `data/models/` subdirectories
   are keyed by `research.run.id`, generate fresh runs on an empty database rather than
   copying old `data/models/` folders without their `research.run` rows.

## Documentation

- [Engine: backtests and live sessions](docs/project/engine.md): timing, fills, speed, verification.
- [Sliding-window candles](docs/sliding-windows/README.md) and their [design](docs/sliding-windows/design.md).
- [The data and ingestion](docs/project/ingestion.md), the [roadmap](docs/project/roadmap.md) (the
  steps of the process and the build order), the
  [status](docs/project/status.md) with the current state and next steps, the
  [build log](docs/project/build-log.md) of what was built and found, and the
  prioritized [open items](docs/project/status.md#open-items).
- [Ingestion](docs/project/ingestion.md), the [trade-metrics reference](docs/project/trade-metrics-reference.md) it implements, and the [storage contract](lib/db-research/README.md).
- [Research UI](apps/research-web/README.md).

## Local services and private phone access

`~/git/local-dev` manages this project's services (web on 4400, API on 4401) and the private
Tailscale route to the web UI, https://pauls-macbook-pro.taila9173b.ts.net:4400/; start,
stop, and restart them there. Plain `pnpm dev` runs the web UI on 4400 and the API on 8001.
