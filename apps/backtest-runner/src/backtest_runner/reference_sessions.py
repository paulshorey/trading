"""Compare the sessions that build the stored rows with the reference calendar's.

Stored rows count their index (`slot_ordinal`) on the exchange-calendar sessions of
`calendars.load_sessions`, from a fixed origin. The reference calendar states the same hours
from exchange documents. Where the two agree, the reference's clocks describe the rows; where
they differ, one of them is wrong about when the market was open.
"""

from datetime import UTC, date, datetime, timedelta

from strategy_core import reference_calendar as rc
from strategy_core.market import NS, PRODUCTS
from strategy_core.product_specs import ADDITIONAL_PRODUCTS

from .calendars import load_sessions


def shared_products() -> list[str]:
    return sorted(set(PRODUCTS | ADDITIONAL_PRODUCTS) & set(rc.products()))


def stamp(ns: int) -> str:
    return datetime.fromtimestamp(ns // NS, UTC).strftime("%Y-%m-%dT%H:%MZ")


def compare(root: str, start: date, end: date) -> dict:
    """Scheduled-open intervals of trade dates `start..end` in each calendar, and the trade
    date each gives an interval both hold."""
    products = PRODUCTS | ADDITIONAL_PRODUCTS
    if root not in products or root not in rc.products():
        raise ValueError(f"{root} is not in both calendars: choose from {shared_products()}")
    calendar, _, trading = load_sessions(products[root], start, end, 0)
    low, high = trading[0].open, trading[-1].close
    inside = (calendar.opens >= low) & (calendar.closes <= high)
    engine = set(
        zip(calendar.opens[inside].tolist(), calendar.closes[inside].tolist(), strict=True)
    )
    label = {}
    for session in trading:
        for interval in engine:
            if session.open <= interval[0] and interval[1] <= session.close:
                label[interval] = session.trade_date
    week = timedelta(days=7)
    reference = {}
    for segment in rc.segments(root, max(start - week, rc.FIRST), min(end + week, rc.LAST)):
        interval = (int(segment.open.timestamp()) * NS, int(segment.close.timestamp()) * NS)
        if low <= interval[0] and interval[1] <= high:
            reference[interval] = segment.trade_date
    only_engine, only_reference = sorted(engine - set(reference)), sorted(set(reference) - engine)
    dates = [
        {
            "open": stamp(interval[0]),
            "close": stamp(interval[1]),
            "rows": label[interval].isoformat(),
            "reference": reference[interval].isoformat(),
        }
        for interval in sorted(engine & set(reference))
        if label[interval] != reference[interval]
    ]
    return {
        "product": root,
        "first_open": stamp(low),
        "last_close": stamp(high),
        "row_intervals": len(engine),
        "reference_intervals": len(reference),
        "agree": not only_engine and not only_reference,
        "only_rows": [[stamp(o), stamp(c)] for o, c in only_engine],
        "only_reference": [[stamp(o), stamp(c)] for o, c in only_reference],
        "trade_date_differs": dates,
    }
