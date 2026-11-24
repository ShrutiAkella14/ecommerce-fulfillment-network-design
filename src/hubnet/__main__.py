"""Command-line entry point, run as ``hubnet`` or ``python -m hubnet``."""

import argparse
import sys

from hubnet import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser. Commands are added as each pipeline stage is built."""
    parser = argparse.ArgumentParser(
        prog="hubnet",
        description="Hub-network decision support pipeline (Olist).",
    )
    parser.add_argument("--version", action="version", version=f"hubnet {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments; with no command, print help. Returns the process exit code."""
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
