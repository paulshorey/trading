"""Predeclared six-product walk-forward experiment (docs/project/six-product-experiment.md)."""

import contextlib
import fcntl
import hashlib
import inspect
import json
import os
import tempfile
from datetime import timedelta
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
from psycopg.types.json import Jsonb
from psycopg.types.range import DateRange
from strategy_core import targets

from . import dataset, db, yardstick
from .periods import DEV_END, DEV_START, check_period

PRODUCTS = ("GC", "SI", "NQ", "RTY", "CL", "NG")
FAMILIES = {"metals": ("GC", "SI"), "indices": ("NQ", "RTY"), "energy": ("CL", "NG")}
VARIANTS = {"metals_minute": (2, 60), "six_minute": (6, 60), "six_ten_second": (6, 10)}


def session_files(selection, log, *, cached_only=False):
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
                if cached_only:
                    raise ValueError(f"Missing saved decision rows for {root} {session[0]}: {path}")
                parts = dataset.build_sessions(
                    root, [session], selection["query"], None, include_phase=True
                )["parts"]
                if not parts:
                    raise ValueError(
                        f"No stored decision rows for warm session {root} {session[0]}"
                    )
                with tempfile.NamedTemporaryFile(dir=folder, suffix=".npz") as temp:
                    np.savez(temp, **parts[0])
                    temp.flush()
                    # Link only a complete archive and tolerate concurrent builders.
                    with contextlib.suppress(FileExistsError):
                        path.hardlink_to(temp.name)
            paths.append((code, path))
            if len(paths) % 10 == 0:
                log(f"Prepared {len(paths)} sessions, latest {root} {session[0]}")
    return paths


def load_metadata(paths, gate_columns=()):
    """Load decision rows for reporting, optionally reading the trend gates from each shard."""
    columns = {
        k: [] for k in ("day", "end", "y", "why", "state", "cost_r", "phase", "move", "product")
    }
    if gate_columns:
        columns["gates"] = []
    for code, path in paths:
        with np.load(path) as shard:
            for k in ("day", "end", "y", "why", "state", "cost_r", "phase"):
                columns[k].append(shard[k])
            columns["move"].append(shard["moves"][:, 0])
            columns["product"].append(np.full(len(columns["end"][-1]), code, np.int8))
            if gate_columns:
                columns["gates"].append(shard["x"][:, gate_columns].copy())
    return {k: np.concatenate(v) for k, v in columns.items()}


def load_rows(paths, names, folder):
    """Map all features on disk. Read targets and decision metadata into memory."""
    data = load_metadata(paths)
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


def legacy_rows(paths, names, folder):
    """Older fits had no shard manifest. Check each feature bit against the retained fit matrix."""
    data = load_metadata(paths)
    shape = len(data["day"]), len(names)
    matrices = [p for p in folder.glob("tmp*/features") if p.stat().st_size == np.prod(shape) * 4]
    if len(matrices) != 1:
        raise ValueError("Expected one original legacy fit matrix to verify the decision rows")
    x = np.memmap(matrices[0], dtype="float32", mode="r", shape=shape)
    offset = 0
    for _, path in paths:
        with np.load(path) as shard:
            block = shard["x"]
            stop = offset + len(block)
            if not np.array_equal(x[offset:stop].view(np.uint32), block.view(np.uint32)):
                raise ValueError(f"Legacy fit matrix differs from {path.name}")
            offset = stop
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


# Run 16 predates self-identifying fold files. Its estimator, folding and row-selection
# functions were checked against the frozen source before adding restart support.
LEGACY_SOURCE = "4acd9723d85900c030a0c99d563f51909e8c88fa50f8cd267250709bb3e1d405"
LEGACY_FIT = "94ca2ca0f4d68ef329d472b24ce150e9757a5f7b8377932e0fba58d6251cd76a"


def training_identity():
    digest = hashlib.sha256()
    for func in (
        batches,
        train,
        predict,
        score_fold,
        score_rows_by_month,
        yardstick.month_days,
        yardstick.folds,
        yardstick.fit_trees,
        yardstick.fit_coarse,
        yardstick.blocks,
        yardstick.slope_of,
        yardstick.daily,
    ):
        digest.update(inspect.getsource(func).encode())
    for package in ("numpy", "scipy", "scikit-learn", "joblib"):
        digest.update(f"{package}={version(package)}".encode())
    digest.update((dataset.ROOT / "uv.lock").read_bytes())
    return digest.hexdigest()


def atomic_save(path, write):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(tmp, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            tmp.unlink(missing_ok=True)


def verify_shards(paths, folder, *, create=False):
    manifest = folder / "sessions.json"
    if not create and not manifest.exists():
        raise ValueError("Missing session manifest for saved fits")
    fingerprints = []
    for code, path in paths:
        with path.open("rb") as stream:
            fingerprints.append(
                [code, path.name, hashlib.file_digest(stream, "sha256").hexdigest()]
            )
    if manifest.exists():
        if json.loads(manifest.read_bytes()) != fingerprints:
            raise ValueError("Saved session shard checksum differs")
    elif any(folder.glob("*.joblib")):
        raise ValueError("Missing session manifest for saved fits")
    else:
        atomic_save(manifest, lambda stream: stream.write(json.dumps(fingerprints).encode()))


def run(log=print, *, resume_run=None):
    check_period(DEV_START, DEV_END)
    root = yardstick.MODELS.parent / "six-product"
    with db.connect() as conn:
        if resume_run is None:
            selection = dataset.select(conn, PRODUCTS, DEV_START, DEV_END, 10)
            settings = yardstick.settings() | {
                "variants": VARIANTS,
                "row_seconds": 10,
                "dataset": dataset.settings(10),
                "source": yardstick.source_revision(),
                "training_identity": training_identity(),
                "dataset_key": dataset.cache_key(
                    list(PRODUCTS), DEV_START, DEV_END, selection["names"], selection["inputs"], 10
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
            folder = root / f"run-{run_id}"
            folder.mkdir(parents=True)
        else:
            run_id = resume_run
            folder = root / f"run-{run_id}"
        if not conn.execute("SELECT pg_try_advisory_lock(%s, %s)", (68321, run_id)).fetchone()[0]:
            raise ValueError(f"Six-product run {run_id} already has an active worker")
        row = conn.execute(
            """SELECT products, period, settings, code_sha256, finished_at, result
               FROM research.run WHERE id=%s AND kind='six-product'""",
            (run_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"No saved six-product run {run_id}")
        products, period, settings, digest, finished, result = row
        if finished:
            return result
        if not folder.is_dir():
            raise ValueError(f"Use the original model artifact directory: {folder}")
        with (folder / "resume.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(f"Six-product run {run_id} already has an active worker") from exc
            conn.commit()
            start, end = period.lower, period.upper - timedelta(days=1)
            check_period(start, end)
            current = yardstick.settings(start, end) | {
                "dataset": dataset.settings(10),
                "variants": VARIANTS,
                "row_seconds": 10,
            }
            if tuple(products) != PRODUCTS or any(
                settings.get(k) != v for k, v in json.loads(json.dumps(current)).items()
            ):
                raise ValueError("Six-product experiment definition differs from the saved run")
            identity = training_identity()
            legacy = "training_identity" not in settings
            if legacy:
                if digest != LEGACY_SOURCE or identity != LEGACY_FIT:
                    raise ValueError("Unrecognized legacy training source or environment")
            elif settings["training_identity"] != identity or digest != yardstick.code_digest():
                raise ValueError("Training source or environment differs from the saved run")
            if resume_run is not None:
                selection = dataset.select(conn, products, start, end, 10)
            names = selection["names"]
            if settings["dataset_key"] != dataset.cache_key(
                products, start, end, names, selection["inputs"], 10
            ):
                raise ValueError("Saved dataset identity differs")
            manifest = folder / "sessions.json"
            paths = session_files(selection, log, cached_only=legacy or manifest.exists())
            if not legacy:
                verify_shards(paths, folder, create=True)
            out = {
                "run_id": run_id,
                "period": [start.isoformat(), end.isoformat()],
                "settings": settings,
                "sessions": selection["sessions"],
            }
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                data, x = (
                    legacy_rows(paths, names, folder)
                    if legacy
                    else load_rows(paths, names, Path(tmp))
                )
                gates = x[:, [names.index(n) for n in yardstick.GATE]]
                for target in ("y", "move"):
                    for variant in VARIANTS:
                        fit_variant(
                            x, data, names, settings, folder, tmp, target, variant, legacy, log
                        )
                del x
            report_artifacts(out, data, gates, folder, log)
            if not conn.execute(
                "UPDATE research.run SET finished_at=now(),result=%s WHERE id=%s "
                "AND finished_at IS NULL RETURNING id",
                (Jsonb(out), run_id),
            ).fetchone():
                raise ValueError(f"Run {run_id} was completed by another worker")
            conn.commit()
            return conn.execute(
                "SELECT result FROM research.run WHERE id=%s", (run_id,)
            ).fetchone()[0]


def fit_variant(x, data, names, settings, folder, tmp, target, variant, legacy, log):
    raw, calibrated = (np.full(len(x), np.nan) for _ in range(2))
    dest = folder / f"{target}-{variant}.npz"
    for month, tr, te, _ in score_rows_by_month(data, target, variant):
        if not len(tr) or not len(te):
            raise ValueError(f"No usable rows for {variant} {month} {target}")
        path = folder / f"{target}-{variant}-{month}.joblib"
        fold = {
            "month": month,
            "variant": variant,
            "target": target,
            "train_rows": hashlib.sha256(tr.tobytes()).hexdigest(),
            "test_rows": hashlib.sha256(te.tobytes()).hexdigest(),
        }
        if path.exists():
            saved = joblib.load(path)
            if (
                saved["names"] != names
                or json.loads(json.dumps(saved["settings"])) != settings
                or saved.get("fold", fold if legacy else None) != fold
            ):
                raise ValueError(f"Fold identity differs: {path.name}")
            models = saved["models"]
            if legacy and "fold" not in saved:
                # These native sklearn checkpoints predate the explicit fold signature. Check
                # both fitted sample counts as well as the original archive, when available.
                expected_models = {"trees", "calibrated"} if target == "y" else {"trees"}
                if models.keys() != expected_models or any(
                    int(model._predictors[0][0].nodes["count"][0]) != len(tr)
                    or model.n_features_in_ != len(columns)
                    for model, columns, *_ in models.values()
                ):
                    raise ValueError(f"Legacy model does not match the expected fit: {path.name}")
            raw[te] = predict(x, *models["trees"], te)
            if target == "y":
                model, columns, slope = models["calibrated"]
                calibrated[te] = slope * predict(x, model, columns, te)
            log(f"Replayed {path.name}")
        else:
            if dest.exists():
                raise ValueError(f"Saved forecasts missing their fold: {path.name}")
            log(f"Fitting {path.name} on {len(tr)} rows")
            raw[te], values, models = score_fold(x, data, data[target], tr, te, target == "y", tmp)
            if values is not None:
                calibrated[te] = values
            saved = {"names": names, "models": models, "settings": settings, "fold": fold}
            atomic_save(path, lambda stream, saved=saved: joblib.dump(saved, stream))
    values = {"end": data["end"], "product": data["product"], "raw": raw, "calibrated": calibrated}
    if dest.exists():
        with np.load(dest) as prior:
            if any(not np.array_equal(prior[k], v, equal_nan=True) for k, v in values.items()):
                raise ValueError(f"Replayed forecasts differ from {dest.name}")
    else:
        atomic_save(dest, lambda stream: np.savez(stream, **values))


def dataset_counts(data, rows):
    why = data["why"][rows]
    return {
        "rows": len(why),
        "eligible": int((why == dataset.ELIGIBLE).sum()),
        "excluded": {
            reason: int((why == code).sum()) for code, reason in dataset.INELIGIBLE.items()
        },
    }


def score_rows_by_month(data, target_name, variant):
    day = data["day"]
    count, cadence = VARIANTS[variant]
    ok = (data["why"] == dataset.ELIGIBLE) & np.isfinite(data[target_name])
    if target_name == "y":
        ok &= data["state"] == targets.KNOWN
    fit_ok = ok & (data["product"] < count) & (data["phase"] % cadence == 0)
    for month, tr, te in yardstick.folds(day):
        train = np.flatnonzero(tr & fit_ok)
        test = np.flatnonzero(te & ok)
        yield (
            month,
            train,
            test,
            {
                "train_through": str(yardstick.BASE + timedelta(days=int(day[tr].max()))),
                "purge": str(yardstick.BASE + timedelta(days=int(day[day < day[te].min()].max()))),
                "fit_rows": len(train),
                "fit_dates": len(np.unique(day[train])),
                "scored_rows": len(test),
                "scored_dates": len(np.unique(day[test])),
            },
        )


def product_groups(product):
    groups = {"pooled": np.ones(len(product), bool)}
    groups.update({root: product == i for i, root in enumerate(PRODUCTS)})
    groups.update(
        {
            family: np.isin(product, [PRODUCTS.index(r) for r in roots])
            for family, roots in FAMILIES.items()
        }
    )
    return groups


def comparisons(predictions, target, day, product, offset):
    phases = {str(phase): offset == phase for phase in range(0, 60, 10)}
    phases["intermediate"] = offset != 0
    phases["all"] = np.ones(len(offset), bool)
    groups = product_groups(product)
    common = np.isfinite(target) & np.logical_and.reduce(
        [np.isfinite(f) for f in predictions.values()]
    )
    report = {}
    for phase, at_phase in phases.items():
        for name, group in groups.items():
            rows = group & at_phase & common
            scores = {
                variant: yardstick.pooled_correlation(forecast[rows], target[rows], day[rows])
                for variant, forecast in predictions.items()
            }
            for first, second in [
                ("six_minute", "metals_minute"),
                ("six_ten_second", "six_minute"),
            ]:
                scores[f"{first}_less_{second}"] = yardstick.paired_difference(
                    predictions[first][rows], predictions[second][rows], target[rows], day[rows]
                )
            report[f"{name}.{phase}"] = scores
    return report


def add_scores(out, data, target_name, predictions, calibrated, gates):
    target, day, product, offset = (data[key] for key in (target_name, "day", "product", "phase"))
    out["scores"][target_name] = comparisons(predictions, target, day, product, offset)
    forecast = predictions["metals_minute"]
    august = yardstick.month_days(8)[1]
    metals = (product < len(FAMILIES["metals"])) & (offset == 0) & np.isfinite(forecast)
    out.setdefault("metal_control", {})[target_name] = {
        label: yardstick.pooled_correlation(forecast[rows], target[rows], day[rows])
        for label, rows in {
            "May-Aug": metals & (day < august),
            "Sep-Nov": metals & (day >= august),
            "May-Nov": metals,
        }.items()
    }
    if not calibrated:
        return
    out["scores"]["calibrated_y"] = comparisons(calibrated, target, day, product, offset)
    common = np.logical_and.reduce([np.isfinite(f) for f in calibrated.values()])
    groups = product_groups(product)
    long_ok, short_ok = ~(gates < 0).any(axis=1), ~(gates > 0).any(axis=1)
    out["openings"], out["excess_squared_error"] = {}, {}
    for variant, forecast in calibrated.items():
        _, cadence = VARIANTS[variant]
        out["openings"][variant], out["excess_squared_error"][variant] = {}, {}
        subsets = {
            "minute": common & (offset == 0),
            "intermediate": common & (offset != 0),
            "decision_cadence": common & (offset % cadence == 0),
        }
        for label, subset in subsets.items():
            out["openings"][variant][label] = {
                group: yardstick.openings(
                    forecast[rows],
                    target[rows],
                    data["cost_r"][rows],
                    day[rows],
                    product[rows],
                    [],
                    long_ok[rows],
                    short_ok[rows],
                )
                for group, mask in groups.items()
                if (rows := subset & mask).any()
            }
            out["excess_squared_error"][variant][label] = {
                group: yardstick.summary(
                    (forecast[rows] - target[rows]) ** 2 - target[rows] ** 2, day[rows]
                )
                for group, mask in groups.items()
                if (rows := subset & mask).any()
            }


def report_artifacts(out, data, gates, folder, log, *, allow_partial=False):
    target_names = ("y", "move")
    missing = {
        target: [
            variant for variant in VARIANTS if not (folder / f"{target}-{variant}.npz").is_file()
        ]
        for target in target_names
    }
    incomplete = {target: variants for target, variants in missing.items() if variants}
    if incomplete:
        if len(incomplete) == len(target_names):
            raise ValueError(
                f"No complete saved forecast comparison in {folder}: missing {incomplete}"
            )
        if not allow_partial:
            raise ValueError(
                f"Incomplete saved forecast comparisons in {folder}: missing {incomplete}"
            )
        out["missing_forecasts"] = incomplete
    out["coverage"] = {
        root: dataset_counts(data, data["product"] == i) for i, root in enumerate(PRODUCTS)
    }
    out["folds"] = {}
    out["scores"] = {}
    for target_name in target_names:
        if target_name in incomplete:
            continue
        predictions, calibrated = {}, {}
        out["folds"][target_name] = {}
        for variant in VARIANTS:
            expected = np.zeros(len(data["day"]), bool)
            info = {}
            for month, _, test, fold in score_rows_by_month(data, target_name, variant):
                expected[test] = True
                info[str(month)] = fold
            with np.load(folder / f"{target_name}-{variant}.npz") as stored:
                if not all(np.array_equal(data[key], stored[key]) for key in ("end", "product")):
                    raise ValueError(f"Saved forecasts and rows differ for {target_name} {variant}")
                series = {"raw": predictions}
                if target_name == "y":
                    series["calibrated"] = calibrated
                for name, forecasts in series.items():
                    values = stored[name]
                    if not np.array_equal(np.isfinite(values), expected):
                        raise ValueError(
                            f"Saved {name} forecast coverage differs for {target_name} {variant}"
                        )
                    forecasts[variant] = values
            out["folds"][target_name][variant] = info
        log(f"Reporting {target_name} for six-product run {out['run_id']}")
        add_scores(out, data, target_name, predictions, calibrated, gates)


def report_saved(run_id, log=print):
    """Recompute diagnostics on the saved predictions and original decision rows without fitting."""
    with db.connect() as conn:
        row = conn.execute(
            """SELECT products, period, settings FROM research.run
               WHERE id = %s AND kind = 'six-product'""",
            (run_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"No saved six-product run {run_id}")
        products, period, settings = row
        start, end = period.lower, period.upper - timedelta(days=1)
        check_period(start, end)
        recorded_variants = {name: tuple(shape) for name, shape in settings["variants"].items()}
        if (
            tuple(products) != PRODUCTS
            or recorded_variants != VARIANTS
            or settings["row_seconds"] != 10
            or settings["test_months"] != yardstick.settings(start, end)["test_months"]
        ):
            raise ValueError(f"Six-product run {run_id} uses a different experiment definition")
        selection = dataset.select(conn, products, start, end, 10)
    names = selection["names"]
    key = dataset.cache_key(products, start, end, names, selection["inputs"], 10)
    if key != settings["dataset_key"]:
        raise ValueError(f"Six-product run {run_id} was built from a different dataset")
    paths = session_files(selection, log, cached_only=True)
    folder = yardstick.MODELS.parent / "six-product" / f"run-{run_id}"
    if "training_identity" in settings:
        verify_shards(paths, folder)
    data = load_metadata(paths, tuple(names.index(name) for name in yardstick.GATE))
    out = {
        "run_id": run_id,
        "period": [start.isoformat(), end.isoformat()],
        "settings": settings,
        "sessions": selection["sessions"],
        "report_source": yardstick.source_revision() | {"code_sha256": yardstick.code_digest()},
    }
    report_artifacts(out, data, data["gates"], folder, log, allow_partial=True)
    return out
