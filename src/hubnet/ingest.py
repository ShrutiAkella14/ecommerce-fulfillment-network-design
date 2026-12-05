"""Raw load: verify the source files, then copy each CSV into its raw.* table.

Checks (Phase 2 spec, section 6):
  R03  file size and SHA-256 match config/raw_files.yaml (before any database work)
  R02  CSV header equals the raw table's source columns (same order and spelling)
  R01  rows loaded = data records in the file = expected rows in the manifest
Any failure rolls back the whole load, so the raw layer is never half-loaded.
"""

from __future__ import annotations

import csv
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from hubnet import db
from hubnet.config import RawFile, load_raw_manifest, project_root

logger = logging.getLogger(__name__)

LINEAGE_COLUMNS = ("_source_file", "_row_num", "_loaded_at")
RAW_DDL = Path("sql") / "10_raw" / "10_raw_tables.sql"
SCHEMAS_SQL = Path("sql") / "00_schemas.sql"   # idempotent; lets `load` run on an empty database


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one data-quality check on one table."""

    check_id: str
    table: str
    passed: bool
    detail: str


class RawLoadError(RuntimeError):
    """Raised when any raw-load check fails. Carries every result, passed or failed."""

    def __init__(self, results: list[CheckResult]) -> None:
        self.results = results
        failed = [r for r in results if not r.passed]
        super().__init__("; ".join(f"{r.check_id} {r.table}: {r.detail}" for r in failed))


def sha256_of(path: Path) -> str:
    """SHA-256 of a file, read in 1 MB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_header(path: Path) -> list[str]:
    """First CSV record (the header), ignoring a UTF-8 byte-order mark."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f))


def count_records(path: Path) -> int:
    """Number of CSV data records. Not physical lines: quoted fields may contain line breaks."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        return sum(1 for _ in reader)


def verify_files(files: list[RawFile], raw_dir: Path) -> list[CheckResult]:
    """R03: every file exists and matches its manifest size and SHA-256."""
    results = []
    for rf in files:
        path = raw_dir / rf.file
        if not path.is_file():
            results.append(CheckResult("R03", rf.table, False, f"missing file {rf.file}"))
            continue
        size, digest = path.stat().st_size, sha256_of(path)
        ok = size == rf.size_bytes and digest == rf.sha256
        detail = (
            f"{size:,} bytes, sha256 {digest[:12]}..."
            if ok
            else f"expected {rf.size_bytes:,} bytes / {rf.sha256[:12]}..., found {size:,} / {digest[:12]}..."
        )
        results.append(CheckResult("R03", rf.table, ok, detail))
    return results


def load_raw(root: Path | None = None) -> list[CheckResult]:
    """Verify all files (R03), then load them in one transaction with R02 and R01."""
    root = root or project_root()
    files = load_raw_manifest(root)
    raw_dir = root / "data" / "raw"

    results = verify_files(files, raw_dir)
    if not all(r.passed for r in results):
        raise RawLoadError(results)

    with db.connect() as conn:
        conn.execute("SET client_encoding TO 'UTF8'")
        db.execute_file(conn, root / SCHEMAS_SQL)
        db.execute_file(conn, root / RAW_DDL)
        for rf in files:
            path = raw_dir / rf.file
            columns = [c for c in db.table_columns(conn, "raw", rf.table) if c not in LINEAGE_COLUMNS]
            header = read_header(path)
            if header != columns:
                results.append(CheckResult("R02", rf.table, False, f"header {header} != table {columns}"))
                continue
            results.append(CheckResult("R02", rf.table, True, f"{len(header)} columns match"))

            logger.info("Loading %s -> raw.%s", rf.file, rf.table)
            db.copy_csv(conn, "raw", rf.table, columns, path)
            loaded, records = db.count_rows(conn, "raw", rf.table), count_records(path)
            expected = rf.rows if rf.rows is not None else records
            note = "" if rf.rows is not None else " (no reference yet: record this count in the manifest)"
            results.append(
                CheckResult(
                    "R01",
                    rf.table,
                    loaded == records == expected,
                    f"loaded {loaded:,}, file records {records:,}, expected {expected:,}{note}",
                )
            )

        if not all(r.passed for r in results):
            conn.rollback()
            raise RawLoadError(results)
        conn.commit()
    return results
