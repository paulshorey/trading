"""The reference calendar's session and event clocks as decision inputs."""

from datetime import UTC, date, datetime

import numpy as np
import pytest
from strategy_core import calendar_inputs as ci
from strategy_core import reference_calendar as rc
from strategy_core.decision_inputs import DecisionInputs
from strategy_core.engine import MarketChunk, split_by_second
from strategy_core.features import Unit
from strategy_core.market import NS, SessionCalendar
from strategy_core.pipeline import StageFeatures
from strategy_core.synthetic import random_trades
from test_minutes import CONFIG

FEW = ("fomc_statement", "us_cpi", "settle_gold", "settle_silver", "globex_halt")
DELAY = 100_000_000  # the engine decides 100 ms after a row ends


def ns(*parts):
    return int(datetime(*parts, tzinfo=UTC).timestamp()) * NS


@pytest.fixture
def few(monkeypatch):
    """Clocks of a few events only: resolving every venue calendar takes ten seconds."""
    built = {}
    monkeypatch.setattr(
        ci, "clock", lambda root: built.setdefault(root, ci.CalendarClock(root, FEW))
    )
    return built


def test_each_event_gives_the_time_since_its_last_and_until_its_next_occurrence():
    # GC's session of trade date June 17, 2026: 22:00 UTC on the 16th to 21:00 on the 17th.
    # The FOMC statement is at 18:00 UTC; the previous one was April 29, the next is July 29.
    at = np.array([ns(2026, 6, 17, 17), ns(2026, 6, 17, 18), ns(2026, 6, 17, 18, 0, 1)])
    found = ci.CalendarClock("GC", FEW).values(at)
    assert list(found) == [spec.name for spec in ci.specs()]
    expected = {
        "session_open.since_s": [68400, 72000, 72001],
        "session_open.until_s": [18000, 14400, 14399],
        "session_close.since_s": [72000, 75600, 75601],
        "session_close.until_s": [14400, 10800, 10799],
        "fomc_statement.since_s": [49 * 86400 - 3600, 0, 1],
        "fomc_statement.until_s": [3600, 0, 42 * 86400 - 1],
        "settle_gold.since_s": [84600, 1800, 1801],  # 13:30 New York, every clearing day
        "settle_gold.until_s": [1800, 84600, 84599],
    }
    for name, values in expected.items():
        assert found[f"calendar.{name}"].tolist() == values, name
    # An unscheduled halt is counted from once it has happened and never counted down to.
    assert found["calendar.globex_halt.since_s"][0] == (at[0] - ns(2025, 11, 28, 2, 44)) / NS
    assert np.isnan(found["calendar.globex_halt.until_s"]).all()
    # Silver's settlement is not gold's, and an event left out here has no value.
    assert np.isnan(found["calendar.settle_silver.since_s"]).all()
    assert np.isnan(found["calendar.nyse_open.until_s"]).all()
    silver = ci.CalendarClock("SI", FEW).values(at)
    assert silver["calendar.settle_silver.until_s"].tolist() == [1500, 84300, 84299]
    assert np.isnan(silver["calendar.settle_gold.until_s"]).all()
    # Outside an event's covered dates both sides are missing: halts were read from the
    # archive through August 30, 2026.
    later = ci.CalendarClock("GC", FEW).values(np.array([ns(2026, 9, 15, 15)]))
    assert np.isnan(later["calendar.globex_halt.since_s"][0])
    assert later["calendar.fomc_statement.until_s"][0] == 27 * 3600


def test_one_second_at_a_time_equals_a_whole_chunk(monkeypatch):
    clock = ci.CalendarClock("GC", FEW)
    seconds = np.arange(ns(2026, 6, 17, 17, 20), ns(2026, 6, 17, 18, 10), NS)
    searches = []
    nearest = rc._nearest
    monkeypatch.setattr(rc, "_nearest", lambda *a: searches.append(1) or nearest(*a))
    for at in (seconds, seconds + DELAY):  # on the calendar's instants, and just after them
        whole = clock.values(at)
        searches.clear()
        for size in (1, 7):
            parts = [clock.values(at[i : i + size]) for i in range(0, len(at), size)]
            for name, values in whole.items():
                np.testing.assert_array_equal(
                    np.concatenate([part[name] for part in parts]), values, err_msg=name
                )
        # Between two instants of the calendar the occurrences are remembered, not searched.
        assert len(searches) < len(at) * len(clock.tables) / 20
    assert clock.values(np.empty(0, np.int64))["calendar.session_open.since_s"].shape == (0,)


def test_rows_outside_the_reference_sessions_are_refused():
    clock = ci.CalendarClock("GC", FEW)
    opened, closed = ns(2026, 6, 16, 22), ns(2026, 6, 17, 21)
    clock.require_open(np.array([opened + NS, closed]))  # rows end in (open, close]
    for outside in (opened, closed + NS, ns(2026, 6, 20, 12), ns(2009, 6, 1, 15), ns(2030, 1, 2)):
        with pytest.raises(ValueError, match="outside the reference calendar's sessions"):
            clock.require_open(np.array([opened + NS, outside]))
    # Thanksgiving 2026: metals halt at 13:30 Chicago and reopen at 17:00.
    clock.require_open(np.array([ns(2026, 11, 26, 19, 30)]))
    with pytest.raises(ValueError, match="2026-11-26T19:30:01"):
        clock.require_open(np.array([ns(2026, 11, 26, 19, 30, 1)]))
    with pytest.raises(ValueError, match="no product RB"):
        ci.CalendarClock("RB", FEW)


def test_every_product_has_the_same_columns_and_a_model_keeps_its_edition():
    specs = ci.specs()
    assert len(specs) == 2 * (len(rc.event_types()) + 2) == len({s.name for s in specs})
    assert {s.unit for s in specs} == {Unit.SECONDS}
    assert [s.name for s in specs[:4]] == [
        "calendar.session_open.since_s",
        "calendar.session_open.until_s",
        "calendar.session_close.since_s",
        "calendar.session_close.until_s",
    ]
    inputs = DecisionInputs(calendar=True)
    assert inputs.specs == list(specs)
    assert inputs.identity()["calendar"] == {"version": ci.VERSION, "edition": rc.edition()}
    # A model saved before the calendar existed keeps its identity and has no calendar.
    earlier = DecisionInputs.__new__(DecisionInputs)
    earlier.__dict__.update(agreement=True, history=None)
    assert earlier.calendar is False
    assert earlier.identity() == {
        "version": 1,
        "agreement": True,
        "event_history_sha256": None,
    }
    assert DecisionInputs(agreement=True).identity() == earlier.identity()


def test_the_engine_computes_the_clocks_at_every_decision(few):
    """A whole chunk and one second at a time give the same clocks, read at the decision time
    (the row's end plus the close delay), and a session the reference does not have is refused."""
    opened, closed = ns(2026, 6, 16, 22), ns(2026, 6, 17, 21)
    cal = SessionCalendar("t", np.array([opened], np.int64), np.array([closed], np.int64))
    end = opened + 300 * NS
    chunk = MarketChunk(
        "GCQ6",
        opened,
        end,
        random_trades(opened, end, seed=3, rate=2.0),
        np.array([[opened, end]], np.int64),
    )
    inputs = DecisionInputs(calendar=True)
    settings = {"feed_latency": 0, "close_delay": CONFIG.close_delay, "decision_inputs": inputs}
    engine = StageFeatures(cal, **settings)
    whole = engine.update(chunk)
    assert [s.name for s in engine.specs()][-len(inputs.specs) :] == [s.name for s in ci.specs()]
    assert len(whole.end) == 300
    expected = few["GC"].values(whole.end + CONFIG.close_delay)
    assert whole.features["calendar.session_open.since_s"].tolist() == [
        second + CONFIG.close_delay / NS for second in range(1, 301)
    ]
    stepwise = StageFeatures(cal, **settings)
    frames = [stepwise.update(second) for second in split_by_second(chunk, cal, CONFIG)]
    for spec in ci.specs():
        np.testing.assert_array_equal(whole.features[spec.name], expected[spec.name])
        np.testing.assert_array_equal(
            np.concatenate([f.features[spec.name] for f in frames]), expected[spec.name]
        )
    # Saturday: no reference session holds these rows, whatever the engine's calendar says.
    start = ns(2026, 6, 20, 12)
    weekend = SessionCalendar(
        "t", np.array([start], np.int64), np.array([start + 3600 * NS], np.int64)
    )
    closed_day = MarketChunk(
        "GCQ6",
        start,
        start + 60 * NS,
        random_trades(start, start + 60 * NS, seed=4),
        np.array([[start, start + 60 * NS]], np.int64),
    )
    with pytest.raises(ValueError, match="the session calendars disagree"):
        StageFeatures(weekend, **settings).update(closed_day)
    # A refused chunk leaves no trace: the engine's calendar runs on past the reference's
    # close, and a chunk reaching past it is refused before any stage has taken it in.
    late = SessionCalendar("t", np.array([opened], np.int64), np.array([closed + 3600 * NS]))
    within = closed - 60 * NS
    trades = random_trades(within, closed + 60 * NS, seed=5, rate=2.0)

    def part(start, stop):
        keep = (trades.ts_recv > start) & (trades.ts_recv <= stop)
        return MarketChunk(
            "GCQ6", start, stop, trades.take(keep), np.array([[start, stop]], np.int64)
        )

    fresh = StageFeatures(late, **settings).update(part(within, closed))
    retried = StageFeatures(late, **settings)
    with pytest.raises(ValueError, match="the session calendars disagree"):
        retried.update(part(within, closed + 60 * NS))
    again = retried.update(part(within, closed))
    for name, values in fresh.features.items():
        np.testing.assert_array_equal(again.features[name], values, err_msg=name)


@pytest.mark.slow
def test_a_release_whose_minute_is_not_announced_is_never_counted_down_to():
    """The Bank of Japan released its June 16, 2026 statement at 12:19 Tokyo (03:19 UTC), a
    minute nobody knew in advance: no countdown before it, and the elapsed time after it."""
    assert set(ci.events()) >= ci.OBSERVED
    release = ns(2026, 6, 16, 3, 19)
    at = np.array([release - 1140 * NS, release - NS, release, release + 60 * NS])
    clock = ci.CalendarClock("GC", ("boj_decision", "fomc_statement"))
    found = clock.values(at)
    assert np.isnan(found["calendar.boj_decision.until_s"]).all()
    since = found["calendar.boj_decision.since_s"]
    assert since[2:].tolist() == [0, 60] and since[1] > 86400
    assert np.isfinite(found["calendar.fomc_statement.until_s"]).all()
    for i in range(len(at)):  # one second at a time, through the remembered stretch
        one = clock.values(at[i : i + 1])
        np.testing.assert_equal(one["calendar.boj_decision.until_s"][0], np.nan)
        np.testing.assert_equal(one["calendar.boj_decision.since_s"][0], since[i])


def test_every_applicable_event_matches_its_occurrences():
    """Every event of every product against the occurrences themselves: the latest of any
    status at or before the decision, and the earliest scheduled one at or after it."""
    at = np.array(
        [ns(2026, 1, 5, 14, 30), ns(2026, 6, 17, 18), ns(2026, 8, 28, 20, 59, 59)], np.int64
    ) + np.array([0, DELAY, 0])
    for root in ("GC", "SI", "ES", "NQ", "RTY", "CL", "NG"):
        clock = ci.CalendarClock(root)
        found = clock.values(at)
        applicable = [e for e in ci.events() if rc.applies(e, root)]
        assert set(clock.tables) == {*ci.SESSION, *applicable}
        assert 50 < len(applicable) < len(ci.events())
        for event in ci.events():
            since, until = (found[name] for name in ci.names(event))
            if event not in applicable:
                assert np.isnan(since).all() and np.isnan(until).all()
                continue
            first, last = rc.coverage(event)
            items = rc.occurrences(event, first, last)
            every = [int(o.at.timestamp()) * NS for o in items]
            planned = [int(o.at.timestamp()) * NS for o in items if o.status == "scheduled"]
            for i, t in enumerate(at.tolist()):
                day = datetime.fromtimestamp(t // NS, UTC).astimezone(
                    rc.zone(rc.event_types()[event]["zone"])
                )
                covered = first <= day.date() <= last
                before = [x for x in every if x <= t]
                after = [x for x in planned if x >= t]
                want_since = (t - max(before)) / NS if covered and before else np.nan
                want_until = (min(after) - t) / NS if covered and after else np.nan
                if event in ci.OBSERVED:
                    want_until = np.nan
                np.testing.assert_equal(since[i], want_since, err_msg=f"{root} {event}")
                np.testing.assert_equal(until[i], want_until, err_msg=f"{root} {event}")
        seconds = np.arange(ns(2026, 3, 18, 17, 55), ns(2026, 3, 18, 18, 5), NS) + DELAY
        whole = clock.values(seconds)
        for i in range(0, len(seconds), 60):
            one = clock.values(seconds[i : i + 1])
            for name in whole:
                np.testing.assert_equal(one[name][0], whole[name][i], err_msg=name)
    assert date(2026, 6, 17) in {o.local.date() for o in rc.occurrences(
        "fomc_statement", date(2026, 6, 1), date(2026, 6, 30)
    )}  # fmt: skip
