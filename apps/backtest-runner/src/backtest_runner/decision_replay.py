"""Outcome-blind decision replay on stored minute ends shared by all three timeframes."""

from datetime import UTC, date, datetime
from html import escape
from pathlib import Path

import numpy as np
from strategy_core.decision_inputs import FRAMES, SERIES, agreement_values, prefix
from strategy_core.market import NS, PX
from strategy_core.pipeline import STEP_ROWS

from . import dataset, db
from .periods import check_period
from .six_product import PRODUCTS

SAMPLE_DATES = tuple(date(2026, 5, day) for day in range(4, 9))
CASES = (
    "up continuation",
    "down continuation",
    "up slow veto",
    "down slow veto",
    "waiting for confirmation",
)
COLUMNS = (
    "dir",
    "trend",
    "high_class",
    "low_class",
    "high_conf_age_s",
    "low_conf_age_s",
    "high_dist_atr",
    "low_dist_atr",
)
SCALES = {"price": "atr_3", **SERIES}
CLASS = {-1: "lower", 0: "equal", 1: "higher", None: "unclassified"}


def iso(ns):
    sec, fraction = divmod(int(ns), NS)
    return datetime.fromtimestamp(sec, UTC).strftime("%Y-%m-%d %H:%M:%S") + f".{fraction:09d}Z"


def frames(conn, root, day, ids):
    session = conn.execute(
        """SELECT contract_id, contract, first_ordinal, last_ordinal, open_ns, close_ns
           FROM market.front_session WHERE product=%s AND trade_date=%s""",
        (root, day),
    ).fetchone()
    if not session or session[2] is None:
        raise ValueError(f"No stored front session for {root} {day}")
    cid, contract, first, last, op, close = session
    # Use stored times (sessions may include an intraday break). The index joins the
    # timeframe rows; a close, a gap, or a roll never supplies a synthetic price.
    bars = conn.execute(
        """SELECT slot_ordinal,end_ns FROM market.bar_1m WHERE contract_id=%s
        AND slot_ordinal BETWEEN %s AND %s AND end_ns>%s AND end_ns<=%s ORDER BY slot_ordinal""",
        (cid, (first + 59) // 60, last // 60, op, close),
    ).fetchall()
    ordinals = np.array([r[0] * 60 for r in bars], np.int64)
    ends = np.array([r[1] for r in bars], np.int64)
    if not len(bars):
        raise ValueError(f"No minute rows for {root} {day}")
    features, variants = {}, {}
    for tf in FRAMES:
        for kind, scale in SCALES.items():
            table = "pivot_" + ("" if kind == "price" else kind + "_") + tf.rows
            name = prefix(tf, scale)
            vid = ids[f"{table}:{tf.stream}_{scale}"]
            variants[name] = vid
            rows = conn.execute(
                f"""SELECT slot_ordinal,end_ns,{",".join(COLUMNS)} FROM market.{table}
                    WHERE contract_id=%s AND variant_id=%s AND slot_ordinal BETWEEN %s AND %s
                    AND slot_ordinal %% %s=0 AND end_ns>%s AND end_ns<=%s ORDER BY slot_ordinal""",
                (
                    cid,
                    vid,
                    int(ordinals[0] // tf.seconds),
                    int(ordinals[-1] // tf.seconds),
                    60 // tf.seconds,
                    op,
                    close,
                ),
            ).fetchall()
            matrix = np.full((len(bars), len(COLUMNS)), np.nan)
            if rows:
                at = np.array([r[0] * tf.seconds for r in rows])
                idx = np.searchsorted(ordinals, at)
                if (idx == len(ends)).any() or not np.array_equal(ends[idx], [r[1] for r in rows]):
                    raise ValueError(f"Misaligned {root} {day} {name}")
                matrix[idx] = [r[2:] for r in rows]
            features.update({name + "." + c: matrix[:, j] for j, c in enumerate(COLUMNS)})
    return cid, contract, ordinals, ends, features, variants


def examples(features):
    fast, mid, slow = (prefix(tf, "atr_3") + "." for tf in FRAMES)
    f = features
    agreements = agreement_values(f)
    masks = {}
    for label, sign, support, level in (("up", 1, "low", "high"), ("down", -1, "high", "low")):
        breakout = (
            (f[fast + "dir"] == sign)
            & (f[fast + support + "_class"] == sign)
            & (f[fast + level + "_dist_atr"] < 0)
        )
        masks[label + " continuation"] = (
            breakout & (f[mid + "trend"] * sign >= 0) & (f[slow + "trend"] == sign)
        )
        masks[label + " slow veto"] = breakout & (f[slow + "trend"] == -sign)
    waiting = [v == 1 for k, v in agreements.items() if k.endswith("waiting") and ".1m@1s." in k]
    masks["waiting for confirmation"] = np.logical_or.reduce(waiting)
    # Select only examples where the active indicator state at the actual price
    # confirmation can be read back. Fast RSI/CVD snapshots are stored on step ends.
    conf_age = np.where(
        f[fast + "dir"] == -1, f[fast + "high_conf_age_s"], f[fast + "low_conf_age_s"]
    )
    exact = np.isfinite(conf_age) & (conf_age % STEP_ROWS == 0)
    return {
        label: int(i[0]) for label, mask in masks.items() if len(i := np.flatnonzero(mask & exact))
    }


def snapshot(conn, cid, ordinal, end, f, index, variants):
    decision = end + dataset.EXECUTION.close_delay
    pivots = []
    agreement = agreement_values({name: v[index : index + 1] for name, v in f.items()})
    for tf in FRAMES:
        for kind, scale in SCALES.items():
            prefix_name = prefix(tf, scale)
            for code, side in ((1, "high"), (2, "low")):
                age = f[f"{prefix_name}.{side}_conf_age_s"][index]
                if not np.isfinite(age):
                    continue
                row = conn.execute(
                    """SELECT level,class,ext_at_ns,at_ns,available_ns FROM market.pivot_event
                    WHERE contract_id=%s AND variant_id=%s AND slot_ordinal=%s AND kind=%s
                    AND end_ns<=%s AND available_ns<=%s ORDER BY seq DESC LIMIT 1""",
                    (
                        cid,
                        variants[prefix_name],
                        (ordinal - int(age)) // tf.seconds,
                        code,
                        end,
                        decision,
                    ),
                ).fetchone()
                if row is None:
                    raise ValueError(f"Missing confirmed {prefix_name} {side} at {iso(end)}")
                level, cls, extreme, confirm, available = row
                pivots.append(
                    (
                        tf.name,
                        kind,
                        side,
                        CLASS[cls],
                        level / PX if kind == "price" else level,
                        extreme,
                        confirm,
                        available,
                    )
                )
    return pivots, agreement


def price_chart(conn, cid, end, ordinal, prices, tf):
    # Fifteen minutes of seconds for entry timing, four hours of minutes for direction.
    step, count = (1, 900) if tf.seconds == 1 else (60, 240)
    width = (count - 1) * step * NS
    last = ordinal // step
    rows = conn.execute(
        f"""SELECT end_ns,close FROM market.bar_{tf.rows} WHERE contract_id=%s
        AND slot_ordinal BETWEEN %s AND %s AND end_ns BETWEEN %s AND %s ORDER BY slot_ordinal""",
        (cid, last - count + 1, last, end - width, end),
    ).fetchall()
    points = [(t, px / PX if px is not None else None) for t, px in rows]
    known = [px for _, px in points if px is not None]
    if not known:
        return "<p>No observed closes in this window.</p>"
    levels = [r for r in prices if r[0] == tf.name and r[1] == "price"]
    lo, hi = min(known + [r[4] for r in levels]), max(known + [r[4] for r in levels])

    def y(px):
        return 105 - 96 * (px - lo) / (hi - lo or 1)

    parts = []

    def x(t):
        return np.clip(620 * (t - end + width) / width, 0, 620)

    for _, _, side, _, px, extreme, _, published in levels:
        parts.append(
            f'<path stroke="#71838a" stroke-dasharray="4 4" '
            f'd="M{x(published):.2f} {y(px):.2f}H620"/>'
            f'<text x="625" y="{y(px) + 4:.2f}">{side} {px:g}</text>'
        )
        if end - width <= extreme <= end:
            parts.append(
                f'<circle cx="{x(extreme):.2f}" cy="{y(px):.2f}" r="3" fill="#99662e">'
                f"<title>{side} extreme {iso(extreme)}, public {iso(published)}</title>"
                "</circle>"
            )
    path, previous = [], None
    for t, px in points:
        if px is not None:
            command = "L" if previous == t - step * NS else "M"
            point = f"{command}{x(t):.2f} {y(px):.2f}"
            path.append(point + "l0 0" if command == "M" else point)
        previous = t if px is not None else None
    return (
        '<svg role="img" aria-label="Observed closes and confirmed price levels" '
        'viewBox="0 0 740 120"><path fill="none" stroke="#136767" stroke-linecap="round" d="'
        + " ".join(path)
        + '"/>'
        + "".join(parts)
        + f'<text x="0" y="119">{iso(end - width)[11:19]}</text>'
        + f'<text x="620" text-anchor="end" y="119">{iso(end)[11:19]} UTC</text></svg>'
    )


def at_price_confirmation(conn, cid, ordinal, tf, index, features, variants, pivots):
    """Read the active indicator comparator on the price confirmation's own published row."""
    price = prefix(tf, "atr_3")
    direction = features[f"{price}.dir"][index]
    if direction not in (-1, 1):
        return "Price pivot unavailable"
    side, opposite = ("high", "low") if direction == -1 else ("low", "high")
    age = features[f"{price}.{side}_conf_age_s"][index]
    boundary = features[f"{price}.{opposite}_conf_age_s"][index]
    if not np.isfinite(age) or not np.isfinite(boundary):
        return "Price pivot history incomplete"
    pivot = next(r for r in pivots if r[:3] == (tf.name, "price", side))
    cutoff = (ordinal - int(age)) // tf.seconds
    after = (ordinal - int(boundary)) // tf.seconds
    text = [f"At the {pivot[3]} price {side} confirmation ({iso(pivot[-1])})"]
    for source, scale in SERIES.items():
        row = conn.execute(
            f"""SELECT {side}_class,{side}_conf_age_s FROM market.pivot_{source}_{tf.rows}
                WHERE contract_id=%s AND variant_id=%s AND slot_ordinal=%s AND end_ns=%s""",
            (cid, variants[prefix(tf, scale)], cutoff, pivot[-1] - dataset.EXECUTION.close_delay),
        ).fetchone()
        if not row:
            state = "snapshot unavailable"
        elif row[1] is None or row[1] >= (cutoff - after) * tf.seconds:
            state = "waiting"
        else:
            state = f"{CLASS[row[0]]} {side}, {row[1]} open seconds old"
        text.append(f"{source.upper()} {state}")
    return " · ".join(text)


def render_example(conn, cid, symbol, ordinal, end, f, index, variants, label):
    blocks = []
    pivots, agreement = snapshot(conn, cid, ordinal, end, f, index, variants)
    blocks += [
        f"<details><summary>{escape(label)} · {escape(symbol)} · {iso(end)}</summary>",
        f"<p>Decision time {iso(end + dataset.EXECUTION.close_delay)}. "
        "The chart ends at the last completed second.</p>",
        "<h3>Fast price structure · last 15 minutes</h3>",
        price_chart(conn, cid, end, ordinal, pivots, FRAMES[0]),
        "<h3>Slow price structure · last 4 hours</h3>",
        price_chart(conn, cid, end, ordinal, pivots, FRAMES[-1]),
    ]
    for tf in FRAMES:
        name = prefix(tf, "atr_3")
        trend = f[name + ".trend"][index]
        text = []
        for src in SERIES:
            key = f"agreement.{tf.name}.{src}."
            wait, cls, agrees = (
                agreement[key + k][0] for k in ("waiting", "indicator_class", "agrees")
            )
            state = "waiting" if wait == 1 else CLASS.get(cls, "unclassified")
            relation = {0: "differs", 1: "agrees"}.get(agrees, "unknown")
            text.append(f"{src.upper()} {state} ({relation})")
        anchor = at_price_confirmation(conn, cid, ordinal, tf, index, f, variants, pivots)
        blocks.append(
            f"<p><b>{tf.name}</b> · {escape(anchor)}<br>"
            f"At the decision · price trend {trend:g} · {' · '.join(text)}</p>"
        )
    blocks.append(
        "<table><thead><tr>"
        + "".join(
            f"<th>{c}</th>"
            for c in [
                "Window",
                "Series",
                "Pivot",
                "Class",
                "Level",
                "Extreme (UTC)",
                "Confirmation (UTC)",
                "Available (UTC)",
            ]
        )
        + "</tr></thead><tbody>"
    )
    for *fields, level, extreme, confirm, available in pivots:
        cells = [*fields, f"{level:g}", iso(extreme), iso(confirm), iso(available)]
        blocks.append("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in cells) + "</tr>")
    blocks.append("</tbody></table></details>")
    return blocks


def render(day, output: Path, products=PRODUCTS):
    dates = (day,) if day else SAMPLE_DATES
    check_period(dates[0], dates[-1])
    blocks, counts = [], {}
    with db.connect() as conn:
        ids = dataset.variant_ids(conn)
        for root in products:
            counts[root] = []
            blocks.append(f"<h2>{escape(root)}</h2>")
            for trade_date in dates:
                cid, symbol, ordinals, ends, f, variants = frames(conn, root, trade_date, ids)
                for label, index in examples(f).items():
                    if label in counts[root]:
                        continue
                    counts[root].append(label)
                    blocks.extend(
                        render_example(
                            conn,
                            cid,
                            symbol,
                            int(ordinals[index]),
                            int(ends[index]),
                            f,
                            index,
                            variants,
                            label,
                        )
                    )
                if len(counts[root]) == len(CASES):
                    break
            missing = set(CASES) - set(counts[root])
            if missing:
                blocks.append(
                    "<p>No matching minute end for " + escape(", ".join(sorted(missing))) + ".</p>"
                )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Decision replay</title>'
        "<style>body{font:16px system-ui;color:#1b3337;margin:3vw}"
        "details{margin:1em 0;overflow:auto}"
        "summary{cursor:pointer}svg{max-width:860px;width:100%}svg text{font:12px system-ui}"
        "th,td{padding:.3em .65em;text-align:left;white-space:nowrap}"
        "td{font-variant-numeric:tabular-nums}"
        "tr:nth-child(even){background:#f1f5f4}</style><h1>Decision replay</h1>"
        f"<p>{dates[0]} through {dates[-1]}. First matching minute end per case and product "
        "with an archived confirmation snapshot. Times are UTC. "
        "The continuation level is the fast confirmed high for an up move or low for a down move. "
        "Dots mark extremes. Dashed lines begin when each level became public.</p>"
        + "".join(blocks)
        + "</html>"
    )
    output.write_text(html)
    return {
        "trade_dates": [str(d) for d in dates],
        "examples": counts,
        "file": str(output.resolve()),
    }
