# Decision-time replay and optional model inputs

## Inspect development decisions

`uv run research decision-replay ~/tmp_trading/decision-replay.html` exports a self-contained
report for GC/SI, NQ/RTY and CL/NG. The default sample is May 4–8, 2026. Pass `--date YYYY-MM-DD`
to examine one development session. Each example is the earliest matching minute end for the
product across the sample with a stored fast indicator snapshot at the price confirmation.
Fast RSI/CVD states are archived at ten-second ends, so this audit selects fast price
confirmations on that grid. The engine evaluates every second. The report lists absent cases. It reads the front contract and stored
observations, without querying labels, trades taken, or future returns.

An up-continuation example has an upward fast leg following a higher low, with price above
the confirmed high, an upward slow trend and a neutral or upward middle trend. The down example
mirrors it. A veto has the fast setup and an opposing slow trend. A waiting example has a
confirmed price leg awaiting RSI or CVD evidence. These examples describe setups. Trading
also requires a model forecast, a usable book, cost clearance and the portfolio's risk checks.

The charts end at the decision row. The table gives the extreme, confirming observation and
first public timestamp of each latest pivot on the three timeframes. A slow pivot can predate
the plotted window. Each timeframe also shows the last same-side indicator event already
public when price confirmed, its age then in scheduled-open seconds, and the state at the
selected decision. Contract prices and CVD levels in the report are inspection context.

## Test swing agreement

At the three-ATR scale on each timeframe, the open leg identifies the most recently
confirmed price pivot. Compare that high (or low) with the latest **same-side** RSI and CVD
pivot. To qualify, its confirmation must be after the opposite price pivot's confirmation
row. An older or missing indicator confirmation means waiting. Confirmations on the opening
boundary row cannot be ordered across series and also wait. A later confirmation updates
subsequent decisions only. Each series keeps its own normalized swing threshold.

For each indicator and timeframe the model gets four values: waiting, the indicator's
class (lower, equal or higher), agreement with the price class, and signed confirmation
lag in scheduled-open seconds. A positive lag means the indicator confirmed later.
Missing price history leaves the features unknown. A matched first pivot can have unknown
class. Its timestamp alone is insufficient to claim agreement.

```sh
uv run research yardstick GC SI NQ RTY CL NG --agreement --no-horizons
```

This is a step 5 input tested by the step 6 yardstick. The base dataset retains every
original minute-end row and its eligibility. Fit the same estimator with and without the
24 inputs, on the same expanding training dates, purging the last date before every test
month. Report the bracket target and the 60-second diagnostic separately, including the
paired rank difference and interval resampling whole trade dates. A lower bound above
zero at the relevant horizon supports a portfolio test. Only one portfolio's improvement
after costs over the frozen policy would justify changing the trading policy. Use run 16's
horizon results to select that follow-up. Preserve prospective dates for the final test.

## Historical release times

Provide an append-only UTF-8 CSV with this exact header.

```csv
event_id,event_type,products,status,event_at,known_at,source
```

- **event_id** identifies one occurrence across schedule editions. **event_type** is a
  stable lowercase identifier beginning with a letter, for example `rate_decision`,
  `earnings_release` or `filing`. Define the types for the experiment before fitting.
- **products** is a pipe-separated list of roots such as `NQ|RTY`, or `*` for all products.
  Keep the type and scope fixed across revisions of an ID.
- **scheduled** records an announced future time. A changed time gets another scheduled
  row with the same ID. **occurred** records a verified occurrence, including an unscheduled
  filing. **cancelled** removes the prior version and leaves `event_at` empty.
- **event_at** gives the scheduled or actual instant. **known_at** is when the information
  in that particular revision first became public. Both require an explicit UTC offset or
  `Z`, seconds, and at most six fractional digits. **source** identifies the original
  release, notice, timestamped archive or equivalent evidence. Keep revisions individually
  attributable. A current calendar downloaded later does not establish an earlier publication.
- The two model inputs per type are seconds until the nearest currently public schedule,
  and seconds since the latest publicly verified occurrence. A passed schedule alone
  cannot establish that an event happened. A delayed filing appears at publication and
  can then have positive elapsed time. To measure time since a filing became public, use
  its first public dissemination as the occurrence. An earlier private acceptance timestamp
  measures a different interval. Unknown distances are missing. The features can
  span sessions. A row sees revisions through its decision timestamp, including close delay.

```sh
uv run research event-history /path/to/history.csv
uv run research yardstick GC SI NQ RTY CL NG --event-history /path/to/history.csv --no-horizons
```

The validator reports the revision count, feature names and content SHA-256. Model artifacts
carry the exact history and feature definition used in training, which the live and historical
paths both read. Supplying both yardstick switches gives a separate paired comparison for each
family conditional on the other. The standard venue clocks remain available on their existing
edition. The historical release collection is supplied separately.

## Reference calendar clocks

`--calendar` adds the time since and until each kind of event and the session's open and
close: 258 columns from the [reference calendar](reference-calendar.md), with their own
frozen comparison. It combines with the two switches above in the same way.

```sh
uv run research yardstick GC SI NQ RTY CL NG --calendar --no-horizons
```

## Restart a six-product fit

```sh
uv run research six-product --resume-run 16
```

Use the original model directory, source and environment. A database lock and the run
directory's lock protect an active fit. A finished run returns its recorded result. A new
run pins its session shard checksums, code, estimator and dependency identity. Each completed
fold is saved atomically with its target, variant, month, and train/test row identities.
An interrupted fold is fitted from its beginning. A saved fold is scored again and any
existing forecast archive must reproduce before the original database run can finish.

Run 16 uses an older artifact format. Its supported recovery additionally verifies the
retained feature matrix against every cached shard, the recognized frozen source and fit
environment, the saved settings, and each model's training size. Older folds have no
embedded row signature. Preserve their original filenames, matrix, and cache.
