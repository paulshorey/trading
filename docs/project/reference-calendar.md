# Reference calendar: sessions, events and their clocks

The reference calendar holds every time the research needs: scheduled Globex sessions,
recurring market events, dated releases and meetings, and each contract's last-trade and
notice dates, for 15 products from June 7, 2010 through 2027. It was built in the
`trading1s` project and copied here on December 2, 2026. It serves step 1 of the
[process](../../AGENTS.md#the-process-required-order) (when a session starts and ends)
and step 6 (the times are inputs of the decision model).

## In plain words

A market behaves differently before a payrolls report, at the London fix, in the last
minutes before settlement, and in the hour after the Fed speaks. The calendar says when
each of those happens. At every decision the model can read, for each kind of event, two
numbers: how long ago it last happened and how long until it happens next. The product's
own session gives the same two numbers for its open and for its close.

## How events reach the model

Each event type becomes two inputs at every decision second: the seconds since its
previous occurrence and the seconds until its next scheduled one. Only the nearest
occurrence on each side is read. Nothing tracks when a schedule became public (Paul,
December 1, 2026, in `trading1s`; asked for here on December 2).

- An **unscheduled** occurrence (an outage, an emergency rate cut, a circuit-breaker halt)
  never supplies a countdown. It counts as the previous occurrence once it has happened.
- A postponed release is recorded on the date it was actually published, so in the days
  before the postponement was announced the countdown already points at the later date.
  This touches the government-shutdown months, including October 2025 to early 2026 in this
  archive, and is accepted.
- Where the recorded time is the minute a release was seen rather than a time announced
  before it, there is no countdown: the Bank of Japan's statement (it sets no release time)
  and the Copom decision (its time is the press note's stamp). Their elapsed time starts
  once they have happened (`calendar_inputs.OBSERVED`; columns version 2).
- Outside an event's covered dates both numbers are missing, so an unknown period never
  reads as "no event". An event that does not apply to a product is missing for it.

The columns are named `calendar.<event>.since_s` and `calendar.<event>.until_s`, plus
`calendar.session_open.*` and `calendar.session_close.*`: 258 columns, in seconds, the
same for every product so that one model can be fitted on several. Of the 127 event
types, 64 apply to GC, 57 to ES and 60 to CL. They are read at the decision time: the
row's end plus the close delay, so at a release the elapsed time is 0.1 s and the
countdown already points at the next one.

The inputs are opt-in, like swing agreement and the event history
([decision replay](decision-replay.md)). A model fitted with them carries the calendar
edition, and the engine computes the same columns every second in a backtest or a live
session. Whole sessions and one second at a time give identical values.

```sh
uv run research yardstick GC SI NQ RTY CL NG --calendar --no-horizons
```

They stand beside the [dated venue clocks](clock-spec.md#dated-venue-clocks) (`clock.*`),
which give signed seconds to events inside the current session and gate each date by its
publication time. Those stay as they are for the models trained on them.

### The test, frozen before its run

| Item | Value |
| --- | --- |
| Question | Do the calendar clocks add skill to the decision model? |
| Rows | The yardstick's minute-end decision rows of warm front sessions of GC, SI, NQ, RTY, CL and NG on the development dates, with its eligibility |
| Target | The bracket move in R. Also the 60-second move, reported apart |
| Compared | `trees` with the 258 columns against `trees_without_calendar`, fitted in the same run on the same folds |
| Measure | The difference of their pooled rank correlations on the test rows, 95% interval from resampled trade dates with every product's rows of a date together |
| Success | The interval of the difference is above zero at the bracket horizon. That leads to a portfolio test after costs, not to a change of policy |

**Expected before the run:** no detectable gain at the bracket horizon. The clock inputs
of runs 13 and 15 found none. The columns are built anyway: they let the model condition
every other input on what is scheduled, and they let a policy keep entries away from a
close or a release. **Not run yet:** run 16 was still fitting on this machine when the
inputs were built.

## Sessions

The stored rows count their index (`slot_ordinal`) on the sessions of the exchange-calendar
library (`calendars.load_sessions`), from a fixed origin in 2010. Replacing that source
would renumber every stored row, so it stays. The reference calendar checks it instead:

```sh
uv run research calendar compare --start 2025-11-03 --end 2026-11-27
```

- **The archive agrees.** For all nine products in both calendars (GC, SI, PL, ES, NQ, YM,
  RTY, CL, NG) every scheduled-open interval from November 3, 2025 to November 27, 2026 is
  the same in both: 277 or 278 intervals a product. The command exits 1 when any differ.
- **With the calendar inputs on, every row is checked.** A row that ends outside a
  reference session stops the engine or the dataset build with the row's time.
- **Trade dates are labelled differently on bank holidays.** The rows give a session that
  trades on a holiday that day's date. The reference gives it the next clearing date (eight
  sessions a product in the archive, such as Thanksgiving). The intervals are the same.
- **Two known differences outside the archive.** On June 18, 2027 (Juneteenth observed)
  CME's trading-hours data halts metals and energy at 12:00 Chicago and the library at
  13:30: settle this before June 2027 is ingested. On January 9, 2025 equity index futures
  halted at 08:30 Chicago and the library has a full session.
- RB and MGC are not in the reference calendar. The calendar inputs refuse them.

Before June 28, 2021 the library has no 15:15 to 15:30 equity halt, so earlier years differ
throughout; no data of those years is stored here.

## Where the times live

The source of truth is a set of CSV files in
[`lib/strategy-core/src/strategy_core/reference/`](../../lib/strategy-core/src/strategy_core/reference).
Every time is a local wall-clock time with an IANA zone.
[`reference_calendar.py`](../../lib/strategy-core/src/strategy_core/reference_calendar.py)
resolves them to UTC with the pinned tzdata release and refuses a local time that a clock
change skips or repeats.

| File | One row is |
| --- | --- |
| `products.csv`, `product_terms.csv` | A product with its session group; a tick and multiplier regime |
| `session_templates.csv` | A regular weekly segment for a group and era |
| `session_exceptions.csv` | A dated segment that replaces the template for one trade date, or a closed day |
| `event_types.csv` | A named event: category, venue, zone, products it applies to, covered dates |
| `event_rules.csv` | A recurring time for an event and era, with the calendar that gates it |
| `event_dates/*.csv` | A dated occurrence: local date and time, status, time precision |
| `contracts.csv`, `listings.csv` | A delivery month's last trade and first notice; a documented listing date |
| `sources.csv` | A document: URL, archive URL, retrieval date, SHA-256 |

A product uses its group's session template unless its trade date has exception rows. A
recurring rule applies on its weekdays when its gate allows (a library calendar's open
day, or an instant inside a Globex session). A dated row replaces the rule for that day.
`rc.edition()` is a digest of every file, the resolver and the calendar packages.

The 13 categories: settlement, pit session, venue session (New York, London, Frankfurt,
Tokyo, Shanghai, Hong Kong), fix and auction, central bank, macro release, energy report,
producer meeting, Treasury auction, contract expiry and first notice, index event,
positions report, and market halt. How each was collected and checked, and what is
missing, is in `docs/project/reference-calendar.md` of `trading1s`.

## Using the calendar

Read times through the resolver or the database copy, never from the CSV files directly.

```python
from datetime import date

from strategy_core import calendar_inputs, reference_calendar as rc

rc.segments("ES", date(2026, 11, 25), date(2026, 11, 30))  # sessions by trade date
rc.occurrences("fomc_statement", date(2026, 6, 1), date(2026, 6, 30))
since, until = rc.distances(ends_ns, "fomc_statement")  # one event, in seconds
calendar_inputs.clock("GC").values(decision_ns)  # all 258 model columns
```

```sh
uv run research calendar check                    # validate every file, print counts
uv run research calendar sessions --product ES --start 2026-11-25 --end 2026-11-30
uv run research calendar events --product GC --start 2026-06-17 --end 2026-06-17
uv run research calendar load                     # store this edition in PostgreSQL
```

`load` applies pending migrations (0019 creates the tables) and writes one immutable
edition to the `trading` database: `market.calendar_edition`, `_product`,
`_product_term`, `_session`, `_event`, `_occurrence`, `_contract`, `_listing` and
`_source`, every table keyed by `edition`. Instants are `timestamptz`; `_local` columns
are wall times in the row's `zone`. An edition is stored once for one range, so `load`
takes only the full range and refuses `--start` and `--end`. The files stay the source
of truth: the tables are a copy for queries and the UI.

```sql
-- The occurrences behind the two inputs of one event at one decision.
SELECT (SELECT max(occurs_at) FROM market.calendar_occurrence
        WHERE edition = c.edition AND event = 'fomc_statement' AND occurs_at <= c.at),
       (SELECT min(occurs_at) FROM market.calendar_occurrence
        WHERE edition = c.edition AND event = 'fomc_statement' AND status = 'scheduled'
          AND occurs_at >= c.at)
FROM (SELECT edition, timestamptz '2026-06-17 17:00+00' AS at
      FROM market.calendar_edition ORDER BY loaded_at DESC LIMIT 1) c;
```

- **Use `status` and `time_precision`.** Only `scheduled` rows feed a countdown. `approx`
  marks a rule-based date, a nominal time or a date-level event such as an OPEC meeting.
- **An event applies** to a product when its scope names the product, its session group, or
  `all`.
- **Scheduled is not observed.** A scheduled segment can have no trades.

## Kept in step with trading1s

The files are collected and corrected in `trading1s`, whose `scripts/calendar/` and
archived documents build them. Here they are an exact copy: the reference folder, the
resolver and its tests are byte for byte the same, so both projects resolve the same
edition (`3e30679e…`, the one stored in the `trading1s` database on December 2, 2026).

```sh
scripts/sync-reference-calendar.sh      # copy from ~/git/trading1s and compare editions
uv run research calendar check
uv run research calendar compare --start 2025-11-03 --end 2026-11-27
uv run research calendar load           # after the change is merged
```

Do not edit the copied files here: make the correction in `trading1s` and sync. A new
edition is stored beside the earlier ones. A model trained on an edition is replayed only
on that edition; a changed file is refused until the model is fitted again or the earlier
files are checked out.

What was written here: `calendar_inputs.py` (the model columns), the `calendar` switch of
`DecisionInputs`, `reference_sessions.py` (the comparison), the `calendar` command, and
migration 0019. The `trading1s` partition builder, its sealed clock dataset and its GC
2021 entry veto were not copied: they belong to its one-second-bar engine.
