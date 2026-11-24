"""Command-line entry point, run as ``hubnet`` or ``python -m hubnet``.

The command line is the presentation layer: it prints results for the user.
Library modules log; they never print.
"""

import argparse
import logging
import sys

from hubnet import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser. Commands are added as each pipeline stage is built."""
    parser = argparse.ArgumentParser(
        prog="hubnet",
        description="Hub-network decision support pipeline (Olist).",
    )
    parser.add_argument("--version", action="version", version=f"hubnet {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("load", help="verify the 9 raw CSVs (R03) and load them into the raw schema (R02, R01)")
    return parser


def _print_results(results) -> None:
    for r in results:
        print(f"{r.check_id:<4} {r.table:<34} {'PASS' if r.passed else 'FAIL'}  {r.detail}")


def _cmd_load() -> int:
    from hubnet.ingest import RawLoadError, load_raw

    try:
        results = load_raw()
    except RawLoadError as exc:
        _print_results(exc.results)
        print("\nRaw load FAILED: nothing was committed.")
        return 1
    _print_results(results)
    print(f"\nRaw load complete: {len(results)} checks passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the chosen command. Returns the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "load":
        return _cmd_load()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
