import argparse
import json
import sys
from datetime import date
from pathlib import Path

import psycopg


def calendar(args) -> str | None:
    """Run one `calendar` action and print its result. Returns why it failed, if it did."""
    from strategy_core.reference_calendar import FIRST, LAST, event_types, products

    from . import calendar_store

    start, end = args.start or FIRST, args.end or LAST
    if start > end:
        raise ValueError(f"The range {start}..{end} is reversed")
    if args.product and args.product not in products():
        raise ValueError(f"The reference calendar has no product {args.product}")
    unknown = sorted(set(args.event) - set(event_types()))
    if unknown:
        raise ValueError(f"The reference calendar has no event {', '.join(unknown)}")
    if args.action in ("sessions", "events"):
        if args.action == "sessions" and not args.product:
            raise ValueError("Give --product for calendar sessions")
        found = (
            calendar_store.session_rows(args.product, start, end)
            if args.action == "sessions"
            else calendar_store.event_rows(start, end, args.product, args.event)
        )
        for record in found:
            print(json.dumps(record))
        return None
    failed = None
    if args.action == "check":
        result = calendar_store.summary(start, end)
        if result["problems"]:
            failed = f"The reference calendar has {len(result['problems'])} problems"
    elif args.action == "compare":
        from . import reference_sessions

        roots = [args.product] if args.product else reference_sessions.shared_products()
        result = [reference_sessions.compare(root, start, end) for root in roots]
        differ = [found["product"] for found in result if not found["agree"]]
        if differ:
            failed = f"Scheduled sessions differ for {', '.join(differ)}"
    else:
        if (start, end) != (FIRST, LAST):
            # An edition is stored once, for one range: a partial load would claim it.
            raise ValueError(f"calendar load stores the full range {FIRST}..{LAST}: omit the dates")
        from . import db

        with db.connect() as conn:
            db.migrate(conn)
            result = calendar_store.load(conn, start, end)
    print(json.dumps(result, indent=2))
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(prog="research", description="Trading research runner")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("catalog", help="List products and dates with MBP-1 files on disk")
    p.add_argument("--verify", action="store_true", help="Check every file's size and SHA-256")
    p = sub.add_parser("backtest", help="Run a spec as fast as possible and save the result")
    p.add_argument("spec", type=Path)
    p.add_argument("--no-save", action="store_true")
    p = sub.add_parser("verify", help="Check whole-session and second-by-second runs match")
    p.add_argument("spec", type=Path)
    p.add_argument("--sessions", type=int, default=1)
    p = sub.add_parser("rehearse", help="Replay sessions through the live path in real time")
    p.add_argument("spec", type=Path)
    p.add_argument("--speed", type=float, default=60.0, help="1 = real time; 0 = no waiting")
    p.add_argument("--sessions", type=int, default=1)
    p = sub.add_parser("clocks", help="Store dated clock occurrences by venue trade date")
    p.add_argument("products", nargs="+")
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p = sub.add_parser(
        "calendar",
        help="The reference calendar of sessions and events: check, print, store, or compare",
        description="check: validate every reference file. sessions, events: print JSON Lines. "
        "load: store this edition in PostgreSQL. compare: the sessions that build the stored "
        "rows against the reference's (docs/project/reference-calendar.md).",
    )
    p.add_argument("action", choices=("check", "sessions", "events", "load", "compare"))
    p.add_argument("--product", help="Product root; required for sessions")
    p.add_argument("--start", type=date.fromisoformat, help="First trade date (default: first)")
    p.add_argument("--end", type=date.fromisoformat, help="Last trade date (default: last)")
    p.add_argument("--event", action="append", default=[], help="Limit events by name")
    p = sub.add_parser("db", help="PostgreSQL: status, migrate, or register downloaded files")
    p.add_argument("action", choices=("status", "migrate", "register"))
    p = sub.add_parser(
        "ingest",
        help="Store second and minute rows with their 1m@1s and 1h@1m candle features",
        description="plan: show what would be built (reads DBN files to find rolls, writes no "
        "rows). run: build it; safe to rerun or interrupt. status: what is stored.",
    )
    p.add_argument("action", choices=("plan", "run", "status"))
    p.add_argument("products", nargs="*", help="Product roots, for example GC SI")
    p.add_argument("--contract", help="One explicit contract, such as GCZ6, instead of rolls")
    p.add_argument("--start", type=date.fromisoformat, help="First trade date (YYYY-MM-DD)")
    p.add_argument("--end", type=date.fromisoformat, help="Last trade date (YYYY-MM-DD)")
    p.add_argument(
        "--lead-sessions",
        type=int,
        help="Sessions stored before a contract becomes front, so its values have settled "
        "(default: derived from the stages' warm-ups, at least 40)",
    )
    p.add_argument("--workers", type=int, help="Parallel processes (default: cores - 2)")
    p.add_argument(
        "--rebuild",
        action="store_true",
        help="Replace contracts stored by other code or settings, or missing earlier sessions",
    )
    p = sub.add_parser(
        "yardstick",
        help="The first decision model's forecast and horizon map (docs/project/yardstick-spec.md)",
        description="Builds the decision dataset from stored rows and the DBN files, fits the "
        "walk-forward forecast of the move ahead, and reports its skill. The run is recorded "
        "in research.run; models go to data/models/.",
    )
    p.add_argument("products", nargs="+", help="Product roots, for example GC SI")
    p.add_argument("--start", type=date.fromisoformat, help="First trade date (YYYY-MM-DD)")
    p.add_argument("--end", type=date.fromisoformat, help="Last trade date, before the holdout")
    p.add_argument("--workers", type=int, help="Parallel processes (default: cores - 2, at most 8)")
    p.add_argument("--rebuild", action="store_true", help="Build the dataset again")
    p.add_argument("--agreement", action="store_true", help="Compare price/RSI/CVD swing agreement")
    p.add_argument("--event-history", type=Path, help="Point-in-time event history CSV")
    p.add_argument(
        "--calendar",
        action="store_true",
        help="Compare the reference calendar's session and event clocks",
    )
    p.add_argument("--no-horizons", action="store_true", help="Skip the horizon map")
    p = sub.add_parser(
        "policy",
        help="The first decision model's policy in the engine (docs/project/yardstick-spec.md)",
        description="Replays every policy cell of the spec on the test months with the models "
        "of one `research yardstick` run. The run is recorded in research.run.",
    )
    p.add_argument("model_run", type=int, help="The yardstick run whose models decide")
    p.add_argument("products", nargs="+", help="Product roots, for example GC SI")
    p.add_argument("--workers", type=int, help="Parallel processes (default: cores - 2, at most 8)")
    p = sub.add_parser(
        "six-product", help="Run the frozen six-product walk-forward and decision-offset comparison"
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--resume-run", type=int, help="Verify and continue an existing run")
    mode.add_argument(
        "--report-run", type=int, help="Report complete comparisons from saved forecasts"
    )
    p = sub.add_parser("decision-replay", help="Export decision-time swing examples to HTML")
    p.add_argument("output", type=Path)
    p.add_argument("--date", type=date.fromisoformat, help="Default: May 4–8, 2026")
    p = sub.add_parser(
        "event-history", help="Validate a dated release history and report its edition"
    )
    p.add_argument("csv", type=Path)
    p = sub.add_parser("serve", help="Local research API for the web UI")
    p.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    try:
        if args.command == "serve":
            from .server import serve

            serve(args.port)
            return
        if args.command == "calendar":
            failed = calendar(args)
            if failed:
                parser.exit(1, f"Error: {failed}\n")
            return
        from . import catalog, service

        if args.command == "catalog":
            result = (
                catalog.verify_all()
                if args.verify
                else {
                    "products": catalog.describe(),
                    "unconfigured_parents": catalog.unconfigured_parents(),
                }
            )
        elif args.command == "clocks":
            from . import clock_archive, db

            with db.connect() as conn:
                result = clock_archive.materialize(conn, args.products, args.start, args.end)
        elif args.command == "db":
            from . import db

            with db.connect() as conn:
                if args.action == "status":
                    result = db.status(conn)
                elif args.action == "migrate":
                    result = {"applied": db.migrate(conn)}
                else:
                    result = {
                        "registered": db.register_files(
                            conn, [f for f in catalog.discover(schema=None) if f.present]
                        )
                    }
        elif args.command == "ingest":
            from . import ingest

            if args.action == "status":
                result = ingest.status()
            else:
                if not args.products:
                    parser.error("name at least one product, for example: ingest plan GC SI")
                options = {
                    "contract": args.contract,
                    "start": args.start,
                    "end": args.end,
                    "lead": args.lead_sessions,
                    "rebuild": args.rebuild,
                }
                if args.action == "plan":
                    result = ingest.summarize(ingest.plan(args.products, **options))
                else:
                    result = ingest.run(args.products, workers=args.workers, **options)
        elif args.command == "decision-replay":
            from . import decision_replay

            result = decision_replay.render(args.date, args.output)
        elif args.command == "event-history":
            from strategy_core.event_history import EventHistory

            history = EventHistory.read(args.csv.read_bytes())
            result = {
                "sha256": history.digest,
                "revisions": len(history.records),
                "features": [s.name for s in history.specs],
            }
        elif args.command == "six-product":
            from . import six_product

            def log(line):
                print(line, file=sys.stderr, flush=True)

            result = (
                six_product.run(log=log, resume_run=args.resume_run)
                if args.report_run is None
                else six_product.report_saved(args.report_run, log=log)
            )
        elif args.command == "yardstick":
            from strategy_core.decision_inputs import DecisionInputs
            from strategy_core.event_history import EventHistory

            from . import periods, yardstick

            history = (
                EventHistory.read(args.event_history.read_bytes()) if args.event_history else None
            )
            inputs = (
                DecisionInputs(args.agreement, history, args.calendar)
                if args.agreement or history or args.calendar
                else None
            )

            result = yardstick.run(
                args.products,
                args.start or periods.DEV_START,
                args.end or periods.DEV_END,
                args.workers,
                log=lambda line: print(line, file=sys.stderr, flush=True),
                rebuild=args.rebuild,
                horizons=not args.no_horizons,
                decision_inputs=inputs,
            )
        elif args.command == "policy":
            from . import policy

            result = policy.run(
                args.model_run,
                args.products,
                args.workers,
                log=lambda line: print(line, file=sys.stderr, flush=True),
            )
        elif args.command == "backtest":
            run = service.backtest(json.loads(args.spec.read_text()), save=not args.no_save)
            result = {k: run[k] for k in ("id", "summary", "candidates", "performance")}
        elif args.command == "verify":
            result = service.verify(json.loads(args.spec.read_text()), args.sessions)
        else:
            result = service.rehearse(
                json.loads(args.spec.read_text()),
                args.speed,
                lambda line: print(line, flush=True),
                args.sessions,
            )
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.command == "verify":  # the report is printed either way; a failure exits 1
            failed = service.verify_failures(result)
            if failed:
                parser.exit(1, f"Error: verify failed: {'; '.join(failed)}\n")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, psycopg.Error) as error:
        parser.exit(1, f"Error: {error}\n")
