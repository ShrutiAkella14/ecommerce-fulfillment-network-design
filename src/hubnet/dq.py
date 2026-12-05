"""Data-quality audit log: write check results to dq.run / dq.check_result and enforce PASS/FAIL.

Two entry points:
- run_checks():     snapshot the SQL view dq.v_check (S and G checks) into a new run.
- record_results(): log checks computed in Python (R01-R03 from `hubnet load`).

Results are COMMITTED before DataQualityError is raised, so failures are always on record.
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psycopg

from hubnet import __version__, db
from hubnet.config import project_root

log = logging.getLogger(__name__)

DQ_DDL = Path("sql") / "90_dq" / "90_dq_tables.sql"
SCHEMAS_SQL = Path("sql") / "00_schemas.sql"   # idempotent; the dq schema may not exist yet on an empty database

_INSERT_RESULT = """
    INSERT INTO dq.check_result
        (run_id, check_id, layer, object, severity, rows_checked, rows_failed, threshold, status)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

_SNAPSHOT_VIEW = """
    INSERT INTO dq.check_result
        (run_id, check_id, layer, object, severity, rows_checked, rows_failed, threshold, status)
    SELECT %s, check_id, layer, object, severity, rows_checked, rows_failed, threshold, status
    FROM dq.v_check
"""

_FINISH_RUN = """
    UPDATE dq.run r
    SET finished_at = clock_timestamp(),
        n_checks    = c.n,
        n_failed    = c.n_failed,
        status      = CASE WHEN c.n > 0 AND c.n_failed = 0 THEN 'PASS' ELSE 'FAIL' END
    FROM (SELECT count(*) AS n, count(*) FILTER (WHERE status = 'FAIL') AS n_failed
          FROM dq.check_result WHERE run_id = %s) c
    WHERE r.run_id = %s
"""

_FETCH_RESULTS = """
    SELECT check_id, layer, object, severity, rows_checked, rows_failed, threshold, status
    FROM dq.check_result
    WHERE run_id = %s
    ORDER BY position(left(check_id, 1) IN 'RSXGC'), check_id, object
"""


class DqSetupError(RuntimeError):
    """The database is not ready for checks (e.g. build-sql has not been run)."""


class DataQualityError(RuntimeError):
    """At least one check FAILED. The full run is already committed to dq.check_result."""

    def __init__(self, run_id: int, results: list[CheckRow]):
        self.run_id = run_id
        self.results = results
        failed = [r for r in results if r.status == "FAIL"]
        names = ", ".join(f"{r.check_id} {r.object}" for r in failed)
        super().__init__(f"dq run {run_id}: {len(failed)} of {len(results)} checks FAILED: {names}")


@dataclass(frozen=True)
class CheckRow:
    check_id: str
    layer: str
    object: str
    severity: str
    rows_checked: int | None
    rows_failed: int | None
    threshold: str
    status: str


def git_commit(root: Path) -> str | None:
    """Short HEAD commit, suffixed '-dirty' if there are uncommitted changes; None if git is unavailable."""
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                              capture_output=True, text=True, check=True, timeout=10).stdout.strip()
        changes = subprocess.run(["git", "status", "--porcelain"], cwd=root,
                                 capture_output=True, text=True, check=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return f"{head}-dirty" if changes else head


def ensure_tables(conn: psycopg.Connection, root: Path) -> None:
    db.execute_file(conn, root / SCHEMAS_SQL)
    db.execute_file(conn, root / DQ_DDL)


def _start_run(conn: psycopg.Connection, command: str, root: Path) -> int:
    run_id = conn.execute(
        "INSERT INTO dq.run (command, git_commit, hubnet_version) VALUES (%s, %s, %s) RETURNING run_id",
        (command, git_commit(root), __version__),
    ).fetchone()[0]
    log.info("Started dq run %s (%s)", run_id, command)
    return run_id


def _finish_run(conn: psycopg.Connection, run_id: int) -> list[CheckRow]:
    conn.execute(_FINISH_RUN, (run_id, run_id))
    return [CheckRow(*row) for row in conn.execute(_FETCH_RESULTS, (run_id,)).fetchall()]


def _raise_if_failed(run_id: int, results: list[CheckRow]) -> None:
    if not results or any(r.status == "FAIL" for r in results):
        raise DataQualityError(run_id, results)


def run_checks(root: Path | None = None) -> tuple[int, list[CheckRow]]:
    """Snapshot dq.v_check into a new run; commit; raise DataQualityError if any check failed."""
    root = root or project_root()
    with db.connect() as conn:
        ensure_tables(conn, root)
        if conn.execute("SELECT to_regclass('dq.v_check')").fetchone()[0] is None:
            raise DqSetupError("dq.v_check does not exist; run: hubnet build-sql")
        run_id = _start_run(conn, "check", root)
        conn.execute(_SNAPSHOT_VIEW, (run_id,))
        results = _finish_run(conn, run_id)
        conn.commit()
    _raise_if_failed(run_id, results)
    return run_id, results


def record_results(command: str, rows: list[CheckRow], root: Path | None = None) -> tuple[int, list[CheckRow]]:
    """Log checks computed in Python as a new run; commit; raise DataQualityError if any failed."""
    root = root or project_root()
    with db.connect() as conn:
        ensure_tables(conn, root)
        run_id = _start_run(conn, command, root)
        with conn.cursor() as cur:
            cur.executemany(_INSERT_RESULT, [
                (run_id, r.check_id, r.layer, r.object, r.severity,
                 r.rows_checked, r.rows_failed, r.threshold, r.status)
                for r in rows
            ])
        results = _finish_run(conn, run_id)
        conn.commit()
    _raise_if_failed(run_id, results)
    return run_id, results


def raw_check_rows(results) -> list[CheckRow]:
    """Convert hubnet.ingest CheckResult objects (R01-R03) into dq rows; the comparison detail goes in threshold."""
    return [
        CheckRow(r.check_id, "raw", f"raw.{r.table}", "BLOCK", None,
                 0 if r.passed else 1, r.detail, "PASS" if r.passed else "FAIL")
        for r in results
    ]
