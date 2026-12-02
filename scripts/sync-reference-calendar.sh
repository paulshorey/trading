#!/bin/sh
# Copy the reference calendar from the trading1s checkout, where its files are collected and
# corrected, and show that both checkouts now resolve the same edition.
# Usage: scripts/sync-reference-calendar.sh [path to trading1s]   (default: ~/git/trading1s)
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
source=$(cd "${1:-$HOME/git/trading1s}" && pwd)
core=lib/strategy-core/src/strategy_core
test -f "$source/$core/reference_calendar.py" || {
  echo "No reference calendar in $source" >&2
  exit 1
}
rsync -a --delete "$source/$core/reference/" "$here/$core/reference/"
cp "$source/$core/reference_calendar.py" "$here/$core/reference_calendar.py"
cp "$source/lib/strategy-core/tests/test_reference_calendar.py" "$here/lib/strategy-core/tests/"
edition='from strategy_core import reference_calendar as rc; print(rc.edition())'
theirs=$(cd "$source" && uv run --no-sync python -c "$edition")
ours=$(cd "$here" && uv run --no-sync python -c "$edition")
echo "trading1s edition: $theirs"
echo "this checkout:     $ours"
test "$theirs" = "$ours" || {
  echo "Editions differ: compare the pinned tzdata and pandas-market-calendars versions" >&2
  exit 1
}
git -C "$here" status --short -- "$core/reference" "$core/reference_calendar.py" \
  lib/strategy-core/tests/test_reference_calendar.py
