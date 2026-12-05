"""Download the Olist CSVs into data/raw and verify them against config/raw_files.yaml (Phase 10, step 18k).

    python scripts/download_data.py           download from Kaggle (needs an API token), extract, verify
    python scripts/download_data.py --check   verify the files already in data/raw (no download)
    python scripts/download_data.py --force   download and replace files already in data/raw

Exit code 0 only when all 9 files match the manifest (size and SHA-256, check R03). Then run:
    hubnet run-all --database <name>
"""

import argparse
import sys

from hubnet.config import project_root
from hubnet.download import DownloadError, get_raw_data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only verify the files already in data/raw")
    mode.add_argument("--force", action="store_true", help="replace files already in data/raw")
    args = parser.parse_args(argv)
    try:
        results = get_raw_data(project_root(), check_only=args.check, force=args.force)
    except DownloadError as exc:
        print(f"download_data: {exc}")
        return 1
    for r in results:
        print(f"{r.check_id}  {r.table:<34} {'PASS' if r.passed else 'FAIL'}  {r.detail}")
    failed = [r.table for r in results if not r.passed]
    if failed:
        print(f"\n{len(failed)} of {len(results)} files do not match config/raw_files.yaml: {', '.join(failed)}")
        return 1
    print(f"\nAll {len(results)} files match config/raw_files.yaml. Next: hubnet run-all --database <name>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
