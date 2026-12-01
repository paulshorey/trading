"""Predeclared six-product walk-forward experiment (docs/project/six-product-experiment.md)."""

import contextlib
import tempfile
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
from psycopg.types.json import Jsonb
from psycopg.types.range import DateRange
from strategy_core import targets

from . import dataset, db, yardstick
from .periods import DEV_END, DEV_START

PRODUCTS = ("GC", "SI", "NQ", "RTY", "CL", "NG")
FAMILIES = {"metals": ("GC", "SI"), "indices": ("NQ", "RTY"), "energy": ("CL", "NG")}
VARIANTS = {"metals_minute": (2, 60), "six_minute": (6, 60), "six_ten_second": (6, 10)}


def session_files(selection, log):
    """Keep each session separately so extraction can resume and RAM holds one day."""
    paths = []
    for code, root in enumerate(PRODUCTS):
        for session, identity in zip(
            selection["warm"][root], selection["inputs"]["sessions"][root], strict=True
        ):
            key = dataset.cache_key(
                [root],
                session[0],
                session[0],
                selection["names"],
                {"session": identity, "builders": selection["inputs"]["builders"]},
                10,
            )
            folder = dataset.CACHE / "ten-second" / root
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{session[0]}-{key}.npz"
            if not path.exists():
                (part,) = dataset.build_sessions(
                    root, [session], selection["query"], None, include_phase=True
                )["parts"]
                with tempfile.NamedTemporaryFile(dir=folder, suffix=".npz") as temp:
                    np.savez(temp, **part)
                    temp.flush()
                    # Link only a complete archive and tolerate concurrent builders.
                    with contextlib.suppress(FileExistsError):
                        path.hardlink_to(temp.name)
            paths.append((code, path))
            if len(paths) % 10 == 0:
                log(f"Prepared {len(paths)} sessions, latest {root} {session[0]}")
    return paths


def load_rows(paths, names, folder):
    """Map all features on disk. Read targets and decision metadata into memory."""
    columns = {
        k: [] for k in ("day", "end", "y", "why", "state", "cost_r", "phase", "move", "product")
    }
    for code, path in paths:
        with np.load(path) as shard:
            for k in ("day", "end", "y", "why", "state", "cost_r", "phase"):
                columns[k].append(shard[k])
            columns["move"].append(shard["moves"][:, 0])
            columns["product"].append(np.full(len(columns["end"][-1]), code, np.int8))
    data = {k: np.concatenate(v) for k, v in columns.items()}
    x = np.memmap(
        folder / "features", dtype="float32", mode="w+", shape=(len(data["y"]), len(names))
    )
    offset = 0
    for _, path in paths:
        with np.load(path) as shard:
            block = shard["x"]
            x[offset : offset + len(block)] = block
            offset += len(block)
    return data, x


def batches(rows):
    for lo in range(0, len(rows), 2048):
        yield rows[lo : lo + 2048]


def train(x, target, day, train_rows, fit, folder):
    """Use the yardstick estimator with a file-backed float64 training matrix."""
    columns = np.zeros(x.shape[1], bool)
    for rows in batches(train_rows):
        columns |= np.isfinite(x[rows]).any(axis=0)
    selected = np.flatnonzero(columns)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        matrix = np.memmap(
            Path(tmp) / "train", dtype="float64", mode="w+", shape=(len(train_rows), len(selected))
        )
        offset = 0
        for rows in batches(train_rows):
            matrix[offset : offset + len(rows)] = x[np.ix_(rows, selected)]
            offset += len(rows)
        model = fit(matrix, target[train_rows], day[train_rows])
    return model, selected


def predict(x, model, columns, rows):
    return np.concatenate([model.predict(x[np.ix_(batch, columns)]) for batch in batches(rows)])


def score_fold(x, data, target, train_rows, test_rows, bracket, folder):
    day = data["day"]
    model, columns = train(x, target, day, train_rows, yardstick.fit_trees, folder)
    value = predict(x, model, columns, test_rows)
    artifacts = {"trees": (model, columns)}
    calibrated = None
    if bracket:
        outside = np.full(len(train_rows), np.nan)
        for inner, held in yardstick.blocks(day[train_rows], forward=True):
            m, c = train(x, target, day, train_rows[inner], yardstick.fit_coarse, folder)
            outside[held] = predict(x, m, c, train_rows[held])
        slope = yardstick.slope_of(outside, target[train_rows], day[train_rows], by_date=True)
        m, c = train(x, target, day, train_rows, yardstick.fit_coarse, folder)
        calibrated = slope * predict(x, m, c, test_rows)
        artifacts["calibrated"] = (m, c, slope)
    return value, calibrated, artifacts


def run(log=print):
    with db.connect() as conn:
        selection = dataset.select(conn, PRODUCTS, DEV_START, DEV_END, 10)
        names = selection["names"]
        settings = yardstick.settings() | {
            "variants": VARIANTS,
            "row_seconds": 10,
            "dataset": dataset.settings(10),
            "source": yardstick.source_revision(),
            "dataset_key": dataset.cache_key(
                list(PRODUCTS), DEV_START, DEV_END, names, selection["inputs"], 10
            ),
        }
        run_id = conn.execute(
            """INSERT INTO research.run (kind,products,period,settings,code_sha256)
               VALUES ('six-product',%s,%s,%s,%s) RETURNING id""",
            (
                list(PRODUCTS),
                DateRange(DEV_START, DEV_END + timedelta(days=1)),
                Jsonb(settings),
                yardstick.code_digest(),
            ),
        ).fetchone()[0]
        conn.commit()
    folder = yardstick.MODELS.parent / "six-product" / f"run-{run_id}"
    folder.mkdir(parents=True)
    paths = session_files(selection, log)
    out = {
        "run_id": run_id,
        "settings": settings,
        "sessions": selection["sessions"],
        "coverage": {},
        "folds": {},
        "scores": {},
    }
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        data, x = load_rows(paths, names, Path(tmp))
        day, product = data["day"], data["product"]
        offset = data["phase"]
        for i, root in enumerate(PRODUCTS):
            which = product == i
            out["coverage"][root] = dataset_counts(data, which)
        for target_name in ("y", "move"):
            target = data[target_name]
            ok = (data["why"] == dataset.ELIGIBLE) & np.isfinite(target)
            if target_name == "y":
                ok &= data["state"] == targets.KNOWN
            predictions = {}
            for variant, (count, cadence) in VARIANTS.items():
                raw = np.full(len(day), np.nan)
                calibrated = np.full(len(day), np.nan)
                for month, tr, te in yardstick.folds(day):
                    fit_rows = np.flatnonzero(tr & ok & (product < count) & (offset % cadence == 0))
                    score_rows = np.flatnonzero(te & ok)
                    if not len(fit_rows) or not len(score_rows):
                        raise ValueError(f"No usable rows for {variant} {month} {target_name}")
                    log(f"Fitting {variant} {target_name} month {month}, {len(fit_rows)} rows")
                    raw[score_rows], values, artifacts = score_fold(
                        x, data, target, fit_rows, score_rows, target_name == "y", tmp
                    )
                    if values is not None:
                        calibrated[score_rows] = values
                    out["folds"][str(month)] = {
                        "train_through": str(yardstick.BASE + timedelta(days=int(day[tr].max()))),
                        "purge": str(
                            yardstick.BASE + timedelta(days=int(day[day < day[te].min()].max()))
                        ),
                        "test_dates": len(np.unique(day[te])),
                    }
                    joblib.dump(
                        {"names": names, "models": artifacts, "settings": settings},
                        folder / f"{target_name}-{variant}-{month}.joblib",
                    )
                predictions[variant] = raw
                np.savez(
                    folder / f"{target_name}-{variant}.npz",
                    end=data["end"],
                    product=product,
                    raw=raw,
                    calibrated=calibrated,
                )
                if target_name == "y":
                    gates = x[:, [names.index(n) for n in yardstick.GATE]]
                    subset = offset % cadence == 0
                    out.setdefault("openings", {})[variant] = yardstick.openings(
                        calibrated[subset],
                        target[subset],
                        data["cost_r"][subset],
                        day[subset],
                        product[subset],
                        list(PRODUCTS),
                        ~(gates[subset] < 0).any(axis=1),
                        ~(gates[subset] > 0).any(axis=1),
                    )
                    known = np.isfinite(calibrated) & subset
                    out.setdefault("excess_squared_error", {})[variant] = yardstick.summary(
                        (calibrated[known] - target[known]) ** 2 - target[known] ** 2, day[known]
                    )
            out["scores"][target_name] = comparisons(predictions, target, day, product, offset)
    with db.connect() as conn:
        conn.execute(
            "UPDATE research.run SET finished_at=now(),result=%s WHERE id=%s", (Jsonb(out), run_id)
        )
    return out


def dataset_counts(data, rows):
    why = data["why"][rows]
    return {
        "rows": len(why),
        "eligible": int((why == dataset.ELIGIBLE).sum()),
        "excluded": {
            reason: int((why == code).sum()) for code, reason in dataset.INELIGIBLE.items()
        },
    }


def comparisons(predictions, target, day, product, offset):
    groups = {"pooled": np.ones(len(day), bool)}
    groups.update({root: product == i for i, root in enumerate(PRODUCTS)})
    groups.update(
        {
            family: np.isin(product, [PRODUCTS.index(r) for r in roots])
            for family, roots in FAMILIES.items()
        }
    )
    report = {}
    for phase in range(0, 60, 10):
        for name, group in groups.items():
            rows = group & (offset == phase) & np.isfinite(target)
            scores = {}
            for variant, forecast in predictions.items():
                mask = rows & np.isfinite(forecast)
                scores[variant] = yardstick.pooled_correlation(
                    forecast[mask], target[mask], day[mask]
                )
            for first, second in [
                ("six_minute", "metals_minute"),
                ("six_ten_second", "six_minute"),
            ]:
                scores[f"{first}_less_{second}"] = yardstick.paired_difference(
                    predictions[first][rows], predictions[second][rows], target[rows], day[rows]
                )
            report[f"{name}.{phase}"] = scores
    return report
