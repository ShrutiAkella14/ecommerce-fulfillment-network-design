"""Command-line entry point, run as ``hubnet`` or ``python -m hubnet``.

The command line is the presentation layer: it prints results for the user.
Library modules log; they never print.
Run order: hubnet load -> hubnet build-sql -> hubnet check.
"""

import argparse
import logging
import sys

from hubnet import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser. Commands are added as each pipeline stage is built."""
    parser = argparse.ArgumentParser(
        prog="hubnet",
        description="Hub-network decision support pipeline (Olist). Run order: load -> build-sql -> check.",
    )
    parser.add_argument("--version", action="version", version=f"hubnet {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("load", help="verify the 9 raw CSVs (R03), load them into the raw schema (R02, R01) and log the checks")
    commands.add_parser("build-sql", help="rebuild the stg, ref, core, mart, bi and dq layers from sql/ (run after load)")
    commands.add_parser("check", help="run all data-quality checks (S01-S13, G2-G7) and log them to dq.check_result (run after build-sql)")
    return parser


def _print_results(results) -> None:
    for r in results:
        print(f"{r.check_id:<4} {r.table:<34} {'PASS' if r.passed else 'FAIL'}  {r.detail}")


def _count(value) -> str:
    return "" if value is None else f"{value:,}"


def _print_dq(results) -> None:
    print(f"{'ID':<4} {'SEV':<5} {'STATUS':<6} {'FAILED':>9} {'OF':>10}  {'EXPECTED':<9} OBJECT")
    for r in results:
        print(f"{r.check_id:<4} {r.severity:<5} {r.status:<6} {_count(r.rows_failed):>9} "
              f"{_count(r.rows_checked):>10}  {r.threshold:<9} {r.object}")


def _log_raw_checks(results) -> None:
    """Write the R checks to the dq log. A logging problem is reported, never allowed to hide the load result."""
    import psycopg

    from hubnet.db import DatabaseConfigError
    from hubnet.dq import DataQualityError, raw_check_rows, record_results

    try:
        run_id, _ = record_results("load", raw_check_rows(results))
    except DataQualityError as exc:
        print(f"Logged as dq run {exc.run_id} (FAIL).")
    except (psycopg.Error, DatabaseConfigError) as exc:
        print(f"WARNING: the checks could not be written to the dq log: {exc}")
    else:
        print(f"Logged as dq run {run_id} (PASS).")


def _cmd_load() -> int:
    from hubnet.ingest import RawLoadError, load_raw

    try:
        results = load_raw()
    except RawLoadError as exc:
        _print_results(exc.results)
        print("\nRaw load FAILED: nothing was committed.")
        _log_raw_checks(exc.results)
        return 1
    _print_results(results)
    print(f"\nRaw load complete: {len(results)} checks passed.")
    _log_raw_checks(results)
    return 0


def _cmd_build_sql() -> int:
    from hubnet.config import project_root
    from hubnet.db import SqlFileError
    from hubnet.sqlrun import build_all

    root = project_root()
    try:
        plan = build_all(root)
    except SqlFileError as exc:
        print(f"build-sql FAILED, nothing was committed:\n{exc}")
        return 1
    for path in plan:
        print(f"ran  {path.relative_to(root).as_posix()}")
    print(f"\nbuild-sql complete: {len(plan)} files.")
    return 0


def _cmd_check() -> int:
    from hubnet.dq import DataQualityError, DqSetupError, run_checks

    try:
        run_id, results = run_checks()
    except DqSetupError as exc:
        print(f"check could not start: {exc}")
        return 1
    except DataQualityError as exc:
        _print_dq(exc.results)
        print(f"\n{exc}")
        return 1
    _print_dq(results)
    print(f"\ndq run {run_id}: all {len(results)} checks passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the chosen command. Returns the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "load":
        return _cmd_load()
    if args.command == "build-sql":
        return _cmd_build_sql()
    if args.command == "check":
        return _cmd_check()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
