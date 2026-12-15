# Bring the one-second research workflow into trading

**Proposal updated December 14, 2026. Awaiting Paul's approval.** This changes no code,
data, research permissions or services. It replaces the December 4 plan in
[PR #116](https://github.com/paulshorey/trading/pull/116). The work advances steps 1–5
of the [research process](../../AGENTS.md) so step 6 can test a frozen decision model
against the book using the same inputs it learned from historical bars.

## Decision

Keep **`trading` as the repository and execution engine**. Adopt **`trading1s` as the
primary research interface and implementation of one-second bar features**. The first
useful release lets Paul open existing pinned charts, inspect a second and audit inputs
in this app while continuing to run MBP-1 backtests. Transferring a model comes later.
Learn direction and when to stay flat on the longer bar history. Use the shorter MBP-1
history to test order timing and execution. Never train on a column that exists only
in the last year of a long sample as if it were observed throughout.

| Choice | What survives unchanged | Work and risk |
| --- | --- | --- |
| Bring the bar workflow here | MBP-1 ingest identities, database migrations, six-product research, decision replay, engine and trade inspector | Add the bar modules, CLI commands, routes and chart pages. Verify existing file readers before moving any data. |
| Bring MBP-1 into `trading1s` | Bar publications, research commands and dashboard | Restore the original source, stages, execution integration and research tools around conflicting modules, database history and entry points. Keeping the MBP-1 identities is possible, but requires preserving their paths, bytes, settings and package versions there too. |
| Keep both independent | Both working environments | Useful during validation. Long term, two sets of calendar rules and no tested path from a bar signal to an engine decision. |

The deciding factor is where the conflicts fall. The newer project adds 19 top-level
Python modules in core and 46 in the runner. Most can be added alongside existing code.
A direct overlay would replace three files hashed into **every** MBP-1 source identity
and two of the 24 core modules hashed by stages. The local `trading` database is 1,207 GB.
A rebuild is avoidable in either direction. Preserving those dependencies in place is
simpler. Port tested slices from a pinned commit, keeping the original history available.

## What changed since the first plan

Compared [trading at 08ffd5d](https://github.com/paulshorey/trading/tree/08ffd5d5c29e849a2180f3099b2c4c21d52cfc1c)
with [trading1s at 1c87f1c](https://github.com/paulshorey/trading1s/tree/1c87f1cb60e7e2444441724227a774064dc4c5a5).
There were 23 first-parent merges after `dbd6195`. Use the
[one-second guide](https://github.com/paulshorey/trading1s/blob/1c87f1cb60e7e2444441724227a774064dc4c5a5/docs/project/one-second-decisions.md)
and the pinned source as the baseline.

- The active path is `seconds` → `second_data.Dataset` → explorer, inventory, studies,
  fits and replay. `src/seconds/entry.ts` dispatches the current pages. The minute panel,
  earlier three-frame datasets, SQL structure view and `?archive=1` screens support
  historical reproduction. Their research findings do not validate the new features.
- On December 14 the 15 local `data/research/seconds/*/current` manifests described
  **242,993,700 scheduled seconds across 2,879 product-sessions**, all Parquet. GC and CL
  cover January 2020–December 2022, ES and NQ October 2020–December 2022, the other
  eleven November 2021. The vendor archive extends much further. Budget expansion from
  measured partitions, never from requested dates. The seconds directory alone uses 54 GiB.
- The old requirement for identical feature files across the shared year would mix
  different clocks, roll choices and research periods. No current bar decision partition
  overlaps MBP-1 development. The integration tests below need no confirmation outcomes.

## Contracts to preserve

| Question | Bar research | MBP-1 research and execution |
| --- | --- | --- |
| What is known? | Completed OHLCV, dated tick, coverage and calendar. Candle-direction volume is a proxy. | Trades, reported side when available, CVD, spread and best bid/ask with size. Queue position remains unknown. |
| Which history? | 60, 900 and 3,600 scheduled seconds, each ending every second. Same phase at `o−W`. | Existing 60-row windows at `1m@1s`, `10m@10s` and `1h@1m`. Preserve the age of each slower observation. |
| Which features? | Tick-floored price ATR, gap resets, close-confirmed price and RSI pivots. | Spread-floored price ATR and existing price, RSI and CVD structure. Preserve current stage definitions. |
| Which simulator? | `second_study.py` rule replay assumes an eligible next-second open and declared tick costs. | [Engine](engine.md) replays orders against observed trades and quotes with explicit latency and fill assumptions. |
| Where stored? | Immutable files per product and clearing date, versioned manifests and delivery checkpoints. | Original DBN, PostgreSQL stages and existing run artifacts. |

Key every observation by source, dataset revision, product, actual delivery/instrument,
clearing date, segment, ordinal, UTC end and availability time. Declare required
capabilities, units, window, floor, readiness and version per feature. Fail on missing
capabilities. Never infer trade order, aggressor, spread or fills from OHLCV, zero-fill
an unavailable input, or equate two features by name. Keep outcomes out of inputs.

### Research permissions

Keep separate guards in the runner. Apply them before any read, including charts, peers,
exports and replay. Test the day on each side of every boundary and mixed-range requests.

- **Bars** develop on 2010-06-07 through 2022-12-31. Confirmation runs from 2023-01-01
  through 2026-08-31, once per frozen candidate with a stated purpose. Reserve 2026-09-01
  onward. Keep ordinary tools development-only. Before enabling confirmation, enforce an
  atomic reservation by candidate identity and log scope, purpose, pins and outcome of
  the read. The existing append helper alone cannot prevent repeats.
- **MBP-1** keeps [its own dates](../../apps/backtest-runner/src/backtest_runner/periods.py),
  2025-11-07 through 2026-11-27 for development. Preserve existing experiments. A joined
  study must satisfy both policies. Never call the already explored overlap an independent
  final test. Exclude the bar holdout even if MBP-1 permits those dates.
- **During the port**, use development fixtures, synthetic ticks and existing approved
  results. Keep raw source validation separate from model and outcome access. Preserve
  both existing spread-calibration entries in `confirmation-reads.jsonl` and all look logs.
  Freeze the entire policy before any joint confirmation. Reserve newly collected,
  untouched dates for final evaluation. No holdout release is part of this plan.

## Implementation sequence

Each numbered item is a reviewable milestone. Split large ports by the checks below.
Record the upstream SHA, files adapted, fixture pins and differences in each PR.

### 1. Capture a baseline and protect the existing project

- Fetch both main branches. Review changes since the two commits above. Capture the
  chosen revisions, lockfiles, calendar edition, current and referenced older pins,
  partition hashes, audit and run IDs, annotations, logs and bookmarked URLs. Keep
  machine-specific evidence under `~/tmp_trading/` and generated data out of Git.
- Compare [ingest identities](../../apps/backtest-runner/src/backtest_runner/ingest.py)
  and `uv run research ingest plan GC SI` before and after each slice, extending to all
  stored products before cutover. Preserve `calendars.py`, `catalog.py`, `source.py`,
  stage `MODULES`, codec, scan inputs and pinned numeric/source packages. Stop on any
  new stale stage or unexplained rescan. Never override a hash to make it pass.
- Run 16 had no recorded finish or result at review. Check again. Preserve its exact
  recovery checkout, data and environment until completion. Even adding Python files
  under the two source trees changes `yardstick.code_digest()`. Follow the
  [job rules](../../AGENTS.md) and keep active workers on their original source.
- Update the project rules and roadmap in the first approved PR to scope the MBP-1-only,
  60-row and spread-floor rules to that path. Document the bar definitions separately.
  Keep `TRADING_DATABASE_URL` and applied migrations intact. Here 0019 already includes
  calendar listings. The bar file store needs neither upstream 0020 nor 0021.

**Pass when** a clean checkout reproduces the baseline identities, the current run and
trade pages still work, and each product's pinned manifest resolves without writing to it.

### 2. Read existing partitions and bring over the dashboard

1. Add the reader and its dependencies under `apps/backtest-runner/src/backtest_runner`
   and calculations under `lib/strategy-core/src/strategy_core`. Start with `second_data`,
   the format definitions in `second_archive`, and `second_*` inspection, pivot, run,
   annotation and audit readers. Include their calculation dependencies, `chart_overlays`
   and the `second-inspect` and `second-find` CLI commands. Extract the small `panel.PEERS` and
   `feature_archive.fingerprint` dependencies with equality tests. Add PyArrow without
   upgrading hashed dependencies. Supply an explicit read-only bar data root and a
   separate writable test root. Verify manifest, edition, row, pivot and checkpoint
   digests. Reject a broken explicit pin even when a newer publication exists.
2. Mount `api_server.BarHandler`'s seconds routes under `/api/seconds/*` in the existing
   server. Keep `/api/catalog`, `/api/runs` and trade windows unchanged. Give the vendor
   job catalog its own route. Keep loopback, origin, method, size and
   `X-Research-Client` checks for writes. Test annotations only against a scratch copy.
3. Merge Vite page entries, shared layouts, `src/seconds`, imported signal helpers and
   `lib/research-charts/src/timechart` with existing chart exports. Keep the backtest
   form and inspector at `/`. Make `/signals/` the research landing page, `/panel/` its
   alias and `/inventory/` the audit view. Preserve URL pins, hash changes, same-tab
   navigation, default active session, sidebar sizing and notices. Route archive links
   explicitly to the original viewer until their replacements pass reproduction checks.

**Pass when** the original and port return the same timeline, exact point, warm-up,
window, find and inspection values for the same pinned GC sessions below. Compare
display buckets at 1, 5, 30, 300 and 3,600 seconds, rolling 1m/1h and exact cursor
values. Keep buckets inside one segment and delivery.

| GC clearing date | Expected check |
| --- | --- |
| 2021-11-22 | Active GCZ1, 82,800 scheduled seconds. Compare ordinary chart, CLI snapshot and study inputs. |
| 2021-11-23 and 24 | GCZ1 outgoing then GCG2 incoming, 82,800 each. Show both exclusions and allow no new entries or training examples. |
| 2021-11-26 | Active GCG2, two segments, 139,500 seconds. Check the closure, ordinal continuity and readiness. |

Run this in the source checkout. Use its emitted `--url` command in the port to replay
the same pin. At GC revision `7de04dbd7e4a…` the displayed values were `rsi_15 = 19.1224`
and `mom_60 = -3.4271`. The focus second has no print but a valid rolling candle.
Compare the `--format json` output as well.

```sh
uv run research second-inspect --product GC --start 2021-11-22T14:30:00Z \
  --end 2021-11-22T15:30:00Z --at 2021-11-22T15:10:00Z --columns rsi_15,mom_60
```

Run the Chromium flow in `test_second_inspect.py` with `tests/seconds-ai.mjs` and the
inventory audit tests. Exercise selected panes, events, Find where, Tags, Copy for AI,
replay trades/brackets/equity, warm-up explanations, redundancy and screen filters,
retirement export and stale or absent audits. Compare default confirmed pivot sidecars
with fast price and raw `rsi_60`/`mom_60` modes at all five sensitivities. Preserve
confirmation time, provisional hints and right-edge causality. Keep exploratory overlays
and retrospective outcomes out of model inputs.

### 3. Rebuild one product from raw bars, then scale

- Keep `research` bound to `backtest_runner.cli:main`. Register the distinct commands
  from `bar_cli` there, including `reference-sessions`, `seconds` and `second-*`. Use
  `bar-catalog` for the conflicting vendor catalog. Port `bar_archive`, `databento_common`,
  `reference_source`, session validation, roll selection and their transitive helpers.
  Verify job checksums, dated mappings, tick grids, volume, duplicates and coverage
  before deriving rows. Distinguish covered silence, unknown data and closures.
- Port `second_features`, native pivot/window dependencies and reset-aware Wilder
  helpers under bar-specific names. Preserve serialized `rsi_points` and original values
  in bar files. At the [Unit](../../lib/strategy-core/src/strategy_core/features.py)
  boundary expose signed RSI deltas divided by 100 as new `Unit.RATIO` features.
  Keep old models and thresholds on the original scale. Defer any edit of `features.py`
  or `kernels.py` to a planned rebuild. Test scaling of prices with ticks and of
  sizes independently. Keep RSI in its own scale and breach distinct from invalidation.
- Warm each delivery independently across closures. Use prior completed volume and
  dated cutoffs for the front, retain abstentions and both roll exclusions. Require only
  declared inputs. Join a peer at the identical UTC second on its own eligible delivery
  and pin. Test late warm-up, gaps, split and early closes, DST, rolls, negative CL,
  fractional ZN and the RTY listing boundary.
- Preserve NPZ reads and Parquet column projection, exact integer OHLCV and instrument
  IDs, float32 features, pivot sidecars, warm-up counts and fallback, full and periodic
  checkpoints. Build into a new root with `--storage parquet --checkpoint-mode periodic`.
  Lock writers, verify before atomic publication, and test interruption and restart
  across a roll and year boundary. Never point an experimental writer at the old store.

**Calendar check before enabling research.** Both resolvers returned edition
`3e30679e18b7…`. Yet on 2021-11-22 the upstream `Dataset.day` returned finite
`boj_decision.until` for GC and `copom_decision.until` for 6L on all 82,800 seconds each.
[This project's observed-time rule](reference-calendar.md) suppresses both. Keep the
original clock code for read-only reproduction and flag affected inputs from milestone 2. Give corrected
calculations new pins. Test that both countdowns and associated approximation flags
are absent, elapsed times begin at release, and unscheduled events never count down.
Changing `calendar_features.py` in place breaks the reader's code check. Port calendar
generators and evidence before retiring the sync script. Verify edition and sessions.

**Pass when** a scratch GC build from the pinned source matches the old definitions
on unchanged columns, then all 15 November 2021 fixtures pass. Compare bulk, irregular
chunks, restart and single-second runs. Require exact identities for integers, masks,
confirmed events and decisions. Compare floats at stored precision. Publish a difference
report for every intentional change, including code hashes and downstream pins. Measure
bytes, time and free space before approving more product-periods.

### 4. Restore reproducible research

Complete the port of `conditions`, `feature_audit`, `second_model`, `second_summary` and
the runner's `second-study`, `second-screen`, `second-what-followed`, `second-audit`,
`second-fit`, `second-replay` and `second-annotations` with their tests. Preserve
sequence lookbacks, peer dependencies, missingness, per-horizon attribution, look
logging and the input/rule/model inventory. Keep labels separate. Compare ridge and
GBDT, lag masks, chronological folds and bracket reports on fixed development fixtures.
Retain next-open expiry, stop-first ambiguity, break-even timing, unknown coverage,
roll recovery and outstanding positions in the bar ledger.

**Pass when** a pinned spec produces matching eligible rows, exclusions, labels, fold
boundaries, scores within declared tolerances and ledger totals. Verify stale peer pins,
changed code or lockfiles invalidate dependent evidence. Keep earlier reports readable.
`second-fit` produces research reports and `second-replay` runs rules. A deployable
model and a replay consuming its forecasts are separate deliverables.

### 5. Connect the engine only after proving the clocks

[Databento bars](https://databento.com/docs/schemas/ohlcv) stamp the start of a
receive-time interval. [MBP-1 assignment](../../lib/strategy-core/src/strategy_core/bars.py)
uses `max(ts_event, ts_recv + feed_latency − close_delay)`. A direct cast of
`market.bar_1s` can shift a trade across a second.

1. Build a synthetic boundary fixture with late trades, empty seconds, missing coverage
   and a closure. From the same raw MBP-1 trades aggregate a separate receive-time bar
   stream in receive order. Keep the engine's existing event-time stream intact.
   Compare vendor-style OHLCV, coverage and timestamps by outright before comparing
   the independently selected fronts. For any permitted raw overlap audit, record
   mismatches by cause and downstream impact. Keep it isolated from research tools.
2. Feed identical bars and warm-up history through **one** bar implementation, by file
   and incrementally. Require equal masks, feature values at stored precision, pivot
   confirmation times and decisions. Check availability at decision time including
   feed and publication delays. A late input delays or prevents the decision. Block
   transfer on unexplained differences. Keep the dashboard and both providers usable.
3. Give the dashboard a separate MBP-1 provider with explicit source, clock, delivery,
   units and run identity in URLs, snapshots and caches. Show CVD, spread, depth and
   engine trades where available. Disable unsupported inputs. Never join on symbol
   and wall time alone or expose restricted bar dates through this provider.
4. Export one frozen model with ordered inputs, preprocessing, training cutoff, pins,
   code and policy. Verify saved versus loaded predictions. Adapt its decisions to
   `Engine` with rule-based execution. Keep one portfolio. Test market and passive
   orders, latency, missed fills, unknowns, cancellation and close handling. Compare
   shared order intentions under declared bar assumptions and book simulation only
   where meaningful. Report unmatched orders and cost differences by product, hour
   and volatility. Keep historical costs as assumptions with sensitivity ranges.

**Pass when** whole-session and incremental engine runs agree on features, decisions,
orders and trades for a nonempty fixture. Then predeclare a step 6 comparison against
staying flat, with and without tick information on the same eligible decisions. Freeze
horizon, eligibility, target, costs, variants and success criterion. Purge overlapping
labels, fit only on earlier dates and report every variant after costs by side and
product with intervals resampling whole trade dates across products. Follow the
[date restrictions](#research-permissions). Integration alone establishes no edge.

### 6. Cut over with a way back

For each code PR follow [local verification](../../AGENTS.md), including `pnpm lint`,
`pnpm test`, `pnpm build` and, for engine, stage or execution changes,
`uv run research verify apps/backtest-runner/examples/gc-day.json`. Carry over the
focused seconds suite and browser checks. Record tested SHA, counts and skips.

Before switching defaults, reconcile upstream changes since the pin. Copy or mount
`data/databento/ohlcv-1s` and the verified `data/research` trees under managed roots,
including source shards, old pins and dependent artifacts. Document their locations,
commands and historical results by source in the project guides. Verify cold starts
without a sibling checkout, old links, run and annotation counts, file digests, writable
paths and MBP-1 identities. Stop duplicate writers, copy the final log delta and switch
one writer at a time. Roll back by pausing writes, preserving new records, restoring
the old routes and pointers, and reconciling logs before reopening the old writer.
Keep the original checkout, archive viewer, database and services available until
Paul approves retirement separately. No pruning, deletion or repository archival here.

## Decisions requested before implementation

1. Approve `trading` as home, the one-second dashboard as the main research UI and
   the first release through milestone 2.
2. Approve the separate bar window and tick-floor definitions, with existing MBP-1
   stages preserved and no planned rebuild for the port.
3. Keep one trained decision model and rule-based execution. Require a separate
   frozen protocol before any joint confirmation or execution calibration.
