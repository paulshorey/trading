from datetime import date

import joblib
import numpy as np
import pytest
from backtest_runner import dataset, decision_replay, six_product
from strategy_core.decision_inputs import FRAMES, SERIES, DecisionInputs, agreement_values, prefix
from strategy_core.event_history import FIELDS, EventHistory, timestamp
from strategy_core.market import NS


def history(*records):
    return EventHistory.read(("\n".join([",".join(FIELDS), *records]) + "\n").encode())


def test_event_editions_reschedule_cancel_and_disclose_unscheduled_events_as_of_the_decision():
    day = "2026-05-04T09:"

    def row(eid, status, at, known, scope="*"):
        return ",".join(
            [
                eid,
                "release",
                scope,
                status,
                day + at + ":00Z" if at else "",
                day + known + ":00Z",
                "test-fixture",
            ]
        )

    h = history(
        row("a", "scheduled", "30", "00"),
        row("b", "scheduled", "25", "05", "GC|SI"),
        row("a", "scheduled", "20", "10"),
        row("a", "cancelled", "", "15"),
        row("c", "occurred", "12", "18", "GC|SI"),
        row("b", "occurred", "26", "27", "GC|SI"),
    )
    start = timestamp(day + "00:00Z")
    decisions = start + np.array([-1, 0, 6, 10, 15, 18, 25, 26, 27]) * 60 * NS
    expected = [np.nan, 30, 19, 10, 10, 7, 0, np.nan, np.nan]
    found = h.values("GC", decisions)
    np.testing.assert_equal(found["events.release.until_s"], np.array(expected) * 60)
    np.testing.assert_equal(
        found["events.release.since_s"], np.array([np.nan] * 5 + [6, 13, 14, 1]) * 60
    )
    np.testing.assert_equal(
        h.values("NG", decisions)["events.release.until_s"][2:5], [24 * 60, 10 * 60, np.nan]
    )
    for i, t in enumerate(decisions):
        point = h.values("GC", np.array([t]))
        for name in found:
            np.testing.assert_equal(point[name][0], found[name][i])
    with pytest.raises(ValueError, match="ambiguous"):
        history(row("a", "scheduled", "30", "00"), row("a", "cancelled", "", "00"))
    with pytest.raises(ValueError, match="inconsistent"):
        history(row("a", "occurred", "30", "00"))
    with pytest.raises(ValueError, match="timezone"):
        timestamp("2026-05-04T10:00:00")
    with pytest.raises(ValueError, match="timezone"):
        timestamp("2026-05-04T10:00:00+05:99")


def states():
    f = {}
    for tf in FRAMES:
        for scale in ("atr_3", *SERIES.values()):
            p = prefix(tf, scale) + "."
            f[p + "dir"] = np.array([-1, -1, -1, 1, 1, 1, np.nan])
            for side in ("high", "low"):
                if scale == "atr_3":
                    values = (
                        [3, 3, 3, 20, 20, 20, 20] if side == "high" else [20, 20, 20, 3, 3, 3, 3]
                    )
                    classes = [1] * 7 if side == "high" else [-1] * 7
                else:
                    values = [22, 3, 2, 22, 4, 1, 1]
                    classes = [1, -1, 1, -1, 1, -1, 1]
                f[p + side + "_conf_age_s"] = np.array(values)
                f[p + side + "_class"] = np.array(classes)
    return f


def test_swing_pairing_is_mirrored_waits_and_matches_single_decision_inference():
    f = states()
    inputs = DecisionInputs(agreement=True)
    names = list(f)
    data = dict(
        names=names,
        x=np.column_stack(list(f.values())),
        end=np.arange(7) * NS,
        products=["GC", "SI"],
        product=np.array([0, 0, 0, 0, 1, 1, 1]),
        why=np.zeros(7),
    )
    augmented = dataset.with_decision_inputs(data, inputs)
    values = agreement_values(f)
    assert len(inputs.specs) == 24
    assert augmented["why"] is data["why"]
    for tf in FRAMES:
        for source in SERIES:
            g = f"agreement.{tf.name}.{source}."
            np.testing.assert_equal(values[g + "waiting"], [1, 0, 0, 1, 0, 0, np.nan])
            np.testing.assert_equal(values[g + "agrees"], [np.nan, 0, 1, np.nan, 0, 1, np.nan])
            np.testing.assert_equal(
                values[g + "confirmation_lag_s"], [np.nan, 0, 1, np.nan, -1, 2, np.nan]
            )
    for j, spec in enumerate(inputs.specs):
        np.testing.assert_equal(augmented["x"][:, len(names) + j], values[spec.name])
    for i in range(7):
        point = inputs.values("GC", data["end"][i : i + 1], {n: v[i : i + 1] for n, v in f.items()})
        for name in point:
            np.testing.assert_equal(point[name][0], values[name][i])


def test_dataset_events_use_decision_publication_time_and_keep_model_edition(tmp_path):
    h = history("f,filing,GC,occurred,2026-05-04T10:00:00Z,2026-05-04T10:00:00.050Z,fixture")
    start = timestamp("2026-05-04T10:00:00Z")
    inputs = DecisionInputs(history=h)
    base = dict(
        names=[],
        x=np.empty((4, 0)),
        product=np.array([0, 0, 1, 1]),
        products=["GC", "SI"],
        end=np.array([start - NS, start, start - NS, start]),
    )
    result = dataset.with_decision_inputs(base, inputs)
    np.testing.assert_allclose(
        result["x"][:, -1], [np.nan, dataset.EXECUTION.close_delay / NS, np.nan, np.nan]
    )
    path = tmp_path / "model"
    joblib.dump(inputs, path)
    reloaded = joblib.load(path)
    assert reloaded.identity() == inputs.identity()
    np.testing.assert_equal(
        reloaded.values("GC", base["end"], {})["events.filing.since_s"],
        [np.nan, np.nan, np.nan, np.nan],
    )


def test_replay_rejects_prospective_dates_before_querying_db(tmp_path):
    with pytest.raises(ValueError):
        decision_replay.render(date(2026, 12, 1), tmp_path / "audit.html")


def test_atomic_checkpoint_recovers_after_interruption_and_rejects_swapped_month(
    tmp_path, monkeypatch
):
    data = {"end": np.arange(6), "product": np.zeros(6), "y": np.arange(6)}
    x = np.arange(6).reshape(6, 1)

    class Failed(Exception):
        pass

    def folds(*args):
        yield 5, np.array([0, 1]), np.array([2, 3]), {}
        yield 6, np.array([0, 1, 2, 3]), np.array([4, 5]), {}

    from sklearn.dummy import DummyRegressor

    seen = []

    def fit(x, data, target, tr, te, bracket, tmp):
        seen.append(len(tr))
        if seen == [2, 4]:
            raise Failed
        model = DummyRegressor(strategy="mean").fit(x[tr], target[tr])
        values = model.predict(x[te])
        return values, values, {"trees": (model, [0]), "calibrated": (model, [0], 1)}

    monkeypatch.setattr(six_product, "score_rows_by_month", folds)
    monkeypatch.setattr(six_product, "score_fold", fit)

    def run():
        six_product.fit_variant(
            x, data, ["f"], {}, tmp_path, tmp_path, "y", "six_minute", False, lambda _: None
        )

    with pytest.raises(Failed):
        run()
    assert not (tmp_path / "y-six_minute.npz").exists()
    run()
    run()
    assert seen == [2, 4, 4]
    dest = tmp_path / "y-six_minute-6.joblib"
    dest.write_bytes((tmp_path / "y-six_minute-5.joblib").read_bytes())
    with pytest.raises(ValueError, match="Fold identity"):
        run()


def test_native_resume_verifies_dataset_locks_and_finishes_original_database_run(
    database, tmp_path, monkeypatch
):
    import fcntl
    import json

    from backtest_runner import db, yardstick

    monkeypatch.setenv("TRADING_DATABASE_URL", database)
    with db.connect() as conn:
        conn.execute("CREATE SCHEMA research")
        conn.execute("""CREATE TABLE research.run (id serial PRIMARY KEY, kind text,products text[],
                     period daterange,settings jsonb, code_sha256 text,finished_at timestamptz,
                     result jsonb)""")
    monkeypatch.setattr(yardstick, "MODELS", tmp_path / "yardstick")
    names = list(yardstick.GATE)
    selection = {"names": names, "inputs": {}, "sessions": {}}
    monkeypatch.setattr(dataset, "select", lambda *args: selection)
    shard = tmp_path / "session.npz"
    shard.write_bytes(b"sample")
    monkeypatch.setattr(six_product, "session_files", lambda *args, **kwargs: [(0, shard)])
    monkeypatch.setattr(six_product, "load_rows", lambda *args: ({}, np.ones((2, len(names)))))
    calls = []

    def fit(*args):
        calls.append(1)
        if len(calls) == 1:
            raise InterruptedError("simulated interruption")

    monkeypatch.setattr(six_product, "fit_variant", fit)
    monkeypatch.setattr(six_product, "report_artifacts", lambda out, *_: out.update(complete=True))
    with pytest.raises(InterruptedError):
        six_product.run()
    folder = tmp_path / "six-product/run-1"
    assert json.loads((folder / "sessions.json").read_text())[0][1] == "session.npz"
    with (folder / "resume.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ValueError, match="active worker"):
            six_product.run(resume_run=1)
    shard.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum"):
        six_product.run(resume_run=1)
    shard.write_bytes(b"sample")
    selection["inputs"]["builders"] = []
    with pytest.raises(ValueError, match="dataset identity"):
        six_product.run(resume_run=1)
    del selection["inputs"]["builders"]
    assert six_product.run(resume_run=1)["complete"]
    assert six_product.run(resume_run=1)["run_id"] == 1
    assert len(calls) == 7
    with db.connect() as conn:
        assert conn.execute("SELECT id, finished_at IS NOT NULL FROM research.run").fetchall() == [
            (1, True)
        ]


def test_indicator_audit_at_price_confirmation_ignores_later_or_boundary_confirmations(database):
    from backtest_runner import db

    tf = FRAMES[0]
    f = states()
    index, ordinal = 1, 60
    name = prefix(tf, "atr_3")
    # At this as-of row the price high was confirmed at ordinal 57; the leg began at 40.
    assert (
        f[name + ".dir"][index],
        f[name + ".high_conf_age_s"][index],
        f[name + ".low_conf_age_s"][index],
    ) == (-1, 3, 20)
    pub = timestamp("2026-05-04T10:00:00Z")
    pivots = [(tf.name, "price", "high", "higher", 42.0, pub - 2 * NS, pub - NS, pub)]
    variants = {prefix(tf, SERIES["rsi"]): 1, prefix(tf, SERIES["cvd"]): 2}
    with db.connect(database) as conn:
        conn.execute("CREATE SCHEMA market")
        end = pub - dataset.EXECUTION.close_delay
        for source, vid in (("rsi", 1), ("cvd", 2)):
            table = "market.pivot_" + source + "_1s"
            conn.execute(f"""CREATE TABLE {table}(contract_id int,variant_id int,
                     slot_ordinal bigint,end_ns bigint,high_class int,high_conf_age_s int)""")
            with conn.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO {table} VALUES (%s,%s,%s,%s,%s,%s)",
                    [
                        (1, vid, 56, end - NS, 1, 2),
                        (
                            1,
                            vid,
                            57,
                            end,
                            -1 if source == "rsi" else None,
                            3 if source == "rsi" else None,
                        ),
                        (1, vid, 58, end + NS, 1, 0),
                        (2, vid, 57, end, 1, 1),
                    ],
                )
        evidence = decision_replay.at_price_confirmation(
            conn, 1, ordinal, tf, index, f, variants, pivots
        )
        assert "RSI lower high, 3 open seconds old" in evidence
        assert "CVD waiting" in evidence
