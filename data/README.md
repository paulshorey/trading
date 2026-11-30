# Research data

Local data, not in git (except this file). Back it up: the DBN files are the permanent
archive that every stored row is rebuilt from.

| Path                                                                     | Contents                                                                                                             |
| ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| `databento/mbp-1/<ROOT>--<first-date>--<last-date>/`                        | One folder per order, named for the parent(s) and inclusive UTC request dates                      |
| `databento/mbp-1/<job>/glbx-mdp3-YYYYMMDD.mbp-1.dbn.zst`                 | One UTC day of MBP-1: every trade and every change to the best bid and ask, all contracts and spreads of the product |
| `databento/mbp-1/<job>/manifest.json`, `metadata.json`, `condition.json` | File checksums, the job's query (dataset, schema, date range), per-day data quality                                  |
| `databento/definition/` (not downloaded yet)                             | Contract definitions (expirations, tick sizes)                                                                       |
| `runs/`                                                                  | Saved backtest runs (JSON)                                                                                           |

DBN is Databento's binary encoding, compressed with zstd.
Code finds jobs by searching `databento/` for `manifest.json` at any depth
(`apps/backtest-runner/src/backtest_runner/catalog.py`) and reads only `mbp-1` jobs as
market data, so add new downloads as new job folders beside the existing ones and keep them
unchanged. The catalog reads one file per parent and UTC day. For equal coverage, it picks
the first usable job in sorted path order. A later usable copy replaces an earlier copy
that is absent, pending, or missing. If two usable jobs cover different parts of the same
day, `research` refuses to run. Download that day again in one job.

Verify and register new jobs before planning ingestion.

```sh
uv run research catalog --verify   # sizes and SHA-256 against each manifest
uv run research db register        # record files in market.source_file
uv run research ingest plan GC SI  # extend stored rows with the new sessions
```

See [historical data](../docs/project/ingestion.md#the-data-on-this-machine) for what the files contain and how they were
verified, and [ingestion](../docs/project/ingestion.md) for the rows built from them.
