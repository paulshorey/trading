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
    week = timedelta(days=7)
    # The sessions around the range too: a boundary interval one calendar gives to a trade
    # date just outside it still needs the other's label.
    calendar, before, after = load_sessions(products[root], start, end + week, 7)
    trading = [session for session in after if session.trade_date <= end]
    if not trading:
        raise ValueError(f"No {root} sessions between {start} and {end}")
    # Each calendar bounds the comparison with its own sessions of `start..end`, so a session
    # that only one of them has at either end is reported rather than cut off.
    own = rc.segments(root, max(start, rc.FIRST), min(end, rc.LAST))
    low, high = trading[0].open, trading[-1].close
    if own:
        low = min(low, int(own[0].open.timestamp()) * NS)
        high = max(high, int(own[-1].close.timestamp()) * NS)
    inside = (calendar.opens >= low) & (calendar.closes <= high)
    engine = set(
        zip(calendar.opens[inside].tolist(), calendar.closes[inside].tolist(), strict=True)
    )
    label = {}
    for session in (*before, *after):
        for interval in engine:
            if session.open <= interval[0] and interval[1] <= session.close:
                label[interval] = session.trade_date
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
            "rows": label[interval].isoformat() if interval in label else None,
            "reference": reference[interval].isoformat(),
        }
        for interval in sorted(engine & set(reference))
        if label.get(interval) != reference[interval]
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
