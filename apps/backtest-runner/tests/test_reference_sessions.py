"""The sessions that build the stored rows against the reference calendar's."""

from datetime import date

import numpy as np
import pytest
from backtest_runner import dataset, reference_sessions, yardstick
from strategy_core import calendar_inputs as ci
from strategy_core.decision_inputs import DecisionInputs
from strategy_core.market import NS

ARCHIVE = date(2025, 11, 3), date(2026, 11, 27)  # the trade dates with MBP-1 files


def test_the_archive_sessions_are_the_reference_sessions():
    found = reference_sessions.compare("GC", *ARCHIVE)
    assert found["agree"] and found["row_intervals"] == found["reference_intervals"] == 277
    # A session on a bank holiday is labelled with that day in the rows and with the next
    # clearing date in the reference: Thanksgiving 2025 belongs to Friday the 28th.
    assert found["trade_date_differs"][0] == {
        "open": "2025-11-26T23:00Z",
        "close": "2025-11-27T19:30Z",
        "rows": "2025-11-27",
        "reference": "2025-11-28",
    }
    assert len(found["trade_date_differs"]) == 8


def test_a_difference_between_the_calendars_is_reported():
    # January 9, 2025, the day of mourning for President Carter: equity index futures halted
    # at 08:30 Chicago. The exchange-calendar library has a full session.
    found = reference_sessions.compare("ES", date(2025, 1, 6), date(2025, 1, 10))
    assert not found["agree"]
    assert found["only_rows"] == [["2025-01-08T23:00Z", "2025-01-09T22:00Z"]]
    assert found["only_reference"] == [["2025-01-08T23:00Z", "2025-01-09T14:30Z"]]
    with pytest.raises(ValueError, match="not in both calendars"):
        reference_sessions.compare("RB", *ARCHIVE)
    assert reference_sessions.shared_products() == [
        "CL", "ES", "GC", "NG", "NQ", "PL", "RTY", "SI", "YM",
    ]  # fmt: skip


def test_every_product_of_the_archive_agrees_with_the_reference():
    for root in reference_sessions.shared_products():
        found = reference_sessions.compare(root, *ARCHIVE)
        assert found["agree"], root
        assert len(found["trade_date_differs"]) == 8, root


def test_the_dataset_appends_the_clocks_at_each_rows_decision(monkeypatch):
    few = ("fomc_statement", "settle_gold", "settle_silver")
    built = {}
    monkeypatch.setattr(
        ci, "clock", lambda root: built.setdefault(root, ci.CalendarClock(root, few))
    )
    statement = 1_781_719_200 * NS  # 2026-06-17 18:00 UTC
    inputs = DecisionInputs(calendar=True)
    base = dict(
        names=["kept"],
        x=np.arange(4, dtype=np.float32).reshape(4, 1),
        product=np.array([0, 0, 1, 1]),
        products=["GC", "SI"],
        end=np.array([statement - 60 * NS, statement, statement - 60 * NS, statement]),
    )
    found = dataset.with_decision_inputs(base, inputs)
    assert found["names"] == ["kept", *(spec.name for spec in ci.specs())]
    column = {name: i for i, name in enumerate(found["names"])}
    delay = dataset.EXECUTION.close_delay / NS
    np.testing.assert_allclose(
        found["x"][:, column["calendar.fomc_statement.since_s"]],
        [49 * 86400 - 60 + delay, delay] * 2,
    )
    np.testing.assert_allclose(
        found["x"][:, column["calendar.fomc_statement.until_s"]],
        [60 - delay, 42 * 86400 - delay] * 2,
    )
    gold = found["x"][:, column["calendar.settle_gold.since_s"]]
    assert np.isfinite(gold[:2]).all() and np.isnan(gold[2:]).all()
    silver = found["x"][:, column["calendar.settle_silver.since_s"]]
    assert np.isnan(silver[:2]).all() and np.isfinite(silver[2:]).all()
    np.testing.assert_array_equal(found["x"][:, 0], base["x"][:, 0])
    # The yardstick compares the model with and without the family, by its prefix.
    assert {yardstick.group_of(spec.name) for spec in inputs.specs} == {"calendar"}
    # A row that ends while the reference has the market closed stops the build.
    base["end"] = base["end"] + 3 * 86400 * NS  # Saturday
    with pytest.raises(ValueError, match="the session calendars disagree"):
        dataset.with_decision_inputs(base, inputs)
