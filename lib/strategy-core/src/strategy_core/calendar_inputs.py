"""The reference calendar as decision inputs (docs/project/reference-calendar.md).

Each event type gives two numbers at a decision: the seconds since its previous occurrence and
the seconds until its next scheduled one. The product's own session gives the same pair for its
open and for its close. Nothing here reads a price or a trade.

Every product has the same columns, so one model can be fitted on several. An event that does
not apply to a product is missing there, as is a decision outside the event's covered range.
An unscheduled occurrence counts as the previous one once it has happened and never as the
next.

The values are a function of the instant alone, so a whole session and one second at a time
give the same numbers. Between two instants of the calendar the previous and next occurrence
of every event stay the same: a short chunk inside such a stretch reuses them.
"""

from functools import cache

import numpy as np

from . import reference_calendar as rc
from .features import FeatureSpec, Unit

VERSION = 2  # of how the columns are made here: part of a model's identity
FAMILY = "calendar"
SESSION = ("session_open", "session_close")
# Events whose recorded time is the minute a release was seen, not one announced before it:
# the Bank of Japan sets no release time, and the Copom's time is its press note's stamp.
# Counting down to it would tell the model the minute in advance, so it has no `until_s`;
# its `since_s` starts once it has happened, like an unscheduled event's.
OBSERVED = frozenset({"boj_decision", "copom_decision"})
SMALL = 64  # a chunk this short remembers the stretch it ended in


@cache
def events() -> tuple[str, ...]:
    found = tuple(sorted(rc.event_types()))
    if set(found) & set(SESSION):
        raise ValueError("A reference event is named like a session clock")
    return found


@cache
def edition() -> str:
    return rc.edition()


def names(event: str) -> tuple[str, str]:
    return f"{FAMILY}.{event}.since_s", f"{FAMILY}.{event}.until_s"


@cache
def specs() -> tuple[FeatureSpec, ...]:
    described = {
        "session_open": "the product's scheduled session open",
        "session_close": "the product's scheduled session close",
    } | {event: kind["description"] for event, kind in rc.event_types().items()}
    out = []
    for event in (*SESSION, *events()):
        since, until = names(event)
        out.append(FeatureSpec(since, Unit.SECONDS, f"Seconds since {described[event]}"))
        out.append(FeatureSpec(until, Unit.SECONDS, f"Seconds until {described[event]}"))
    return tuple(out)


class CalendarClock:
    """One product's session and event clocks at any instants."""

    def __init__(self, root: str, only: tuple[str, ...] | None = None):
        if root not in rc.products():
            raise ValueError(f"The reference calendar has no product {root}")
        self.root = root
        found = rc.segments(root, rc.FIRST, rc.LAST)
        self.opens = np.array([int(s.open.timestamp()) * rc.NS for s in found], np.int64)
        self.closes = np.array([int(s.close.timestamp()) * rc.NS for s in found], np.int64)
        # per clock: every instant, the scheduled ones, and the covered range [lo, hi)
        self.tables = {
            "session_open": (self.opens, self.opens, int(self.opens[0]), int(self.closes[-1]) + 1),
            "session_close": (
                self.closes,
                self.closes,
                int(self.opens[0]),
                int(self.closes[-1]) + 1,
            ),
        }
        for event in events() if only is None else only:
            if rc.applies(event, root) and rc.coverage(event) is not None:
                every, planned, lo, hi = rc._instants(event)
                if event in OBSERVED:
                    planned = planned[:0]
                self.tables[event] = (every, planned, lo, hi)
        self.breaks = np.unique(
            np.concatenate([np.r_[every, lo, hi] for every, _, lo, hi in self.tables.values()])
        )
        self.stretch: tuple[int, int, dict] | None = None

    def require_open(self, ends: np.ndarray) -> None:
        """Every row must end inside a scheduled segment of the reference calendar: the
        calendar that builds the rows and the reference agree on when the market is open."""
        ends = np.asarray(ends, np.int64)
        index = np.searchsorted(self.closes, ends, side="left")
        safe = np.minimum(index, len(self.closes) - 1)
        outside = (index >= len(self.closes)) | (ends <= self.opens[safe])
        if outside.any():
            first = np.datetime64(int(ends[outside][0]), "ns")
            raise ValueError(
                f"{self.root} row ending {first} UTC is outside the reference calendar's "
                f"sessions ({int(outside.sum())} rows): the session calendars disagree"
            )

    def values(self, at_ns: np.ndarray) -> dict[str, np.ndarray]:
        at = np.asarray(at_ns, np.int64)
        n = len(at)
        missing = np.full(n, np.nan)
        out = dict.fromkeys((spec.name for spec in specs()), missing)
        if not n:
            return out
        low, high = int(at.min()), int(at.max())
        stretch = self.stretch
        if stretch and stretch[0] < low and high < stretch[1]:
            for event, (previous, following) in stretch[2].items():
                since, until = names(event)
                if previous is not None:
                    out[since] = (at - previous) / rc.NS
                if following is not None:
                    out[until] = (following - at) / rc.NS
            return out
        for event, (every, planned, lo, hi) in self.tables.items():
            since, until = names(event)
            out[since], out[until] = rc._nearest(at, every, planned, (at >= lo) & (at < hi))
        if n <= SMALL:
            self.remember(high)
        return out

    def remember(self, instant: int) -> None:
        """Keep each clock's previous and next occurrence for the stretch holding `instant`,
        unless it is itself an instant of the calendar."""
        index = int(np.searchsorted(self.breaks, instant, side="right"))
        if index == 0 or index == len(self.breaks) or self.breaks[index - 1] == instant:
            self.stretch = None
            return
        held = {}
        for event, (every, planned, lo, hi) in self.tables.items():
            previous = following = None
            if lo <= instant < hi:
                i = int(np.searchsorted(every, instant, side="right")) - 1
                previous = int(every[i]) if i >= 0 else None
                j = int(np.searchsorted(planned, instant, side="left"))
                following = int(planned[j]) if j < len(planned) else None
            held[event] = (previous, following)
        self.stretch = (int(self.breaks[index - 1]), int(self.breaks[index]), held)


@cache
def clock(root: str) -> CalendarClock:
    return CalendarClock(root)
