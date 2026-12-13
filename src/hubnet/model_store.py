"""Model results store: model.run and the freight / transit / forecast / network-input / scenario / sensitivity tables (CN-60, CN-61, CN-66, CN-71, CN-75; spec Sec. 5).

The same pattern as hubnet.dq: one row in model.run per command run, with the git commit
(from dq.git_commit, '-dirty' if there are uncommitted changes) and the package version;
result rows carry that run_id; the run ends as PASS or FAIL. Functions take an open
connection and never commit: the caller commits once, so a run is written whole or not at all.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import psycopg
from psycopg import sql

from hubnet import __version__, db
from hubnet.dq import git_commit

if TYPE_CHECKING:
    from hubnet.forecast_run import ForecastRunResult
    from hubnet.freight_run import FreightRunResult
    from hubnet.transit_run import TransitRunResult

MODEL_DDL = Path("sql") / "70_model" / "70_model_tables.sql"
RESULT_TABLES = ("freight_fit", "freight_fit_coef", "freight_fit_eval", "freight_fit_range",
                 "transit_fit", "transit_fit_coef", "transit_fit_eval", "transit_calibration",
                 "transit_resid", "transit_fit_range",
                 "forecast_eval", "forecast_metric", "forecast_design_year", "forecast_summary",
                 "network_input", "network_hub", "network_lane", "network_commodity", "route_option",
                 "param_snapshot", "scenario_summary", "scenario_hub", "scenario_flow", "scenario_linehaul",
                 "solution_check", "sensitivity_point", "switch_point", "scenario_kpi")
NETWORK_TABLES = ("network_input", "network_hub", "network_lane", "network_commodity", "route_option")  # FK order
SCENARIO_TABLES = ("scenario_summary", "scenario_hub", "scenario_flow", "scenario_linehaul")  # FK order
STATUSES = ("PASS", "FAIL")


class ModelStoreError(ValueError):
    """A write request that cannot be stored as asked (unknown table, empty rows, bad status)."""


def ensure_tables(conn: psycopg.Connection, root: Path) -> None:
    """Create the model tables if missing (idempotent; build-sql normally does this)."""
    db.execute_file(conn, root / MODEL_DDL)


def start_run(conn: psycopg.Connection, command: str, root: Path, started_at: datetime | None = None) -> int:
    """Insert a model.run row (status still empty) and return its run_id.

    started_at = when the command began its work (Phase 11, step 19b): results are saved only after
    the computation, so without it started_at is the save time and the run seems to take ~0 s.
    It must carry a time zone (model.run.started_at is timestamptz). None keeps the database default.
    """
    if started_at is None:
        return conn.execute(
            "INSERT INTO model.run (command, git_commit, hubnet_version) VALUES (%s, %s, %s) RETURNING run_id",
            (command, git_commit(root), __version__),
        ).fetchone()[0]
    if started_at.tzinfo is None:
        raise ModelStoreError("started_at must carry a time zone (use datetime.now(timezone.utc))")
    return conn.execute(
        "INSERT INTO model.run (command, git_commit, hubnet_version, started_at) VALUES (%s, %s, %s, %s) "
        "RETURNING run_id",
        (command, git_commit(root), __version__, started_at),
    ).fetchone()[0]


def _plain(value):
    """numpy scalars to Python scalars and NaN to NULL, so psycopg can send them."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def write_rows(conn: psycopg.Connection, table: str, run_id: int,
               rows: Sequence[Mapping[str, object]]) -> int:
    """Insert result rows into model.<table>, each tagged with run_id. Returns the row count."""
    if table not in RESULT_TABLES:
        raise ModelStoreError(f"unknown result table {table!r}; expected one of {RESULT_TABLES}")
    if not rows:
        raise ModelStoreError(f"no rows to write to model.{table}")
    columns = list(rows[0])
    if any(list(r) != columns for r in rows) or "run_id" in columns:
        raise ModelStoreError(f"rows for model.{table} must share the same columns and not set run_id")
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier("model", table),
        sql.SQL(", ").join(map(sql.Identifier, ["run_id", *columns])),
        sql.SQL(", ").join(sql.Placeholder() * (len(columns) + 1)),
    )
    with conn.cursor() as cur:
        cur.executemany(statement, [(run_id, *(_plain(r[c]) for c in columns)) for r in rows])
    return len(rows)


def finish_run(conn: psycopg.Connection, run_id: int, status: str, note: str | None = None) -> None:
    """Close a run: finished_at, PASS or FAIL, and an optional note (e.g. which gate failed)."""
    if status not in STATUSES:
        raise ModelStoreError(f"status must be one of {STATUSES}, got {status!r}")
    updated = conn.execute(
        "UPDATE model.run SET finished_at = clock_timestamp(), status = %s, note = %s WHERE run_id = %s",
        (status, note, run_id),
    ).rowcount
    if updated != 1:
        raise ModelStoreError(f"model.run has no run_id {run_id}")


def latest_pass_run(conn: psycopg.Connection, command: str) -> int | None:
    """The newest PASS run of a command: the only run later phases may read (CN-61)."""
    row = conn.execute(
        "SELECT max(run_id) FROM model.run WHERE command = %s AND status = 'PASS'", (command,)
    ).fetchone()
    return row[0]


def save_freight_run(conn: psycopg.Connection, result: FreightRunResult, root: Path,
                     started_at: datetime | None = None) -> int:
    """Store one freight run: model.run, its four result tables, then PASS or FAIL (CN-61).

    Results are stored whether or not the gates passed; the caller commits once.
    """
    run_id = start_run(conn, "fit-freight", root, started_at)
    write_rows(conn, "freight_fit", run_id, [result.fit])
    write_rows(conn, "freight_fit_coef", run_id, result.coef)
    write_rows(conn, "freight_fit_eval", run_id, result.eval)
    write_rows(conn, "freight_fit_range", run_id, result.range)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def save_transit_run(conn: psycopg.Connection, result: TransitRunResult, root: Path,
                     started_at: datetime | None = None) -> int:
    """Store one transit run: model.run, its six result tables, then PASS or FAIL (CN-61, CN-66)."""
    run_id = start_run(conn, "fit-transit", root, started_at)
    write_rows(conn, "transit_fit", run_id, [result.fit])
    write_rows(conn, "transit_fit_coef", run_id, result.coef)
    write_rows(conn, "transit_fit_eval", run_id, result.eval)
    write_rows(conn, "transit_calibration", run_id, result.calibration)
    write_rows(conn, "transit_resid", run_id, result.resid)
    write_rows(conn, "transit_fit_range", run_id, result.range)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def save_forecast_run(conn: psycopg.Connection, result: ForecastRunResult, root: Path,
                      started_at: datetime | None = None) -> int:
    """Store one forecast run: model.run, its four result tables, then PASS or FAIL (CN-61, CN-71)."""
    run_id = start_run(conn, "forecast", root, started_at)
    write_rows(conn, "forecast_eval", run_id, result.eval)
    write_rows(conn, "forecast_metric", run_id, result.metric)
    write_rows(conn, "forecast_design_year", run_id, result.design)
    write_rows(conn, "forecast_summary", run_id, result.summary)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def save_network_inputs(conn: psycopg.Connection, rows: Mapping[str, Sequence[Mapping[str, object]]],
                        passed: bool, note: str, root: Path, snapshot: Sequence[Mapping[str, object]] = (),
                        started_at: datetime | None = None) -> int:
    """Store one inputs run (CN-75): model.run, the five network tables in foreign-key order, the parameter
    snapshot (Phase 11 step 19b; spec Sec. 20: every run records the values it used), PASS or FAIL.

    rows come from network_inputs.storage_rows; the caller commits once (CN-61 pattern).
    """
    run_id = start_run(conn, "inputs", root, started_at)
    for table in NETWORK_TABLES:
        write_rows(conn, table, run_id, rows[table])
    if snapshot:
        write_rows(conn, "param_snapshot", run_id, snapshot)
    finish_run(conn, run_id, "PASS" if passed else "FAIL", note)
    return run_id


SENSITIVITY_TABLES = ("param_snapshot", "sensitivity_point", "solution_check", "switch_point")


def save_sensitivity_run(conn: psycopg.Connection, result, root: Path, started_at: datetime | None = None) -> int:
    """Store one sensitivity run (spec Sec. 15): model.run, the parameter snapshot, every grid point, the
    identity checks and the switch points, then PASS or FAIL. The caller commits once (CN-61 pattern)."""
    run_id = start_run(conn, "sensitivity", root, started_at)
    for table, rows in (("param_snapshot", result.snapshot), ("sensitivity_point", result.points),
                        ("solution_check", result.checks), ("switch_point", result.switches)):
        if rows:
            write_rows(conn, table, run_id, rows)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def latest_pass_sweep_run(conn: psycopg.Connection, sweep_id: str) -> int | None:
    """The newest PASS sensitivity run that holds points of one sweep (e.g. SW9 for CN-83)."""
    row = conn.execute(
        "SELECT max(r.run_id) FROM model.run r WHERE r.command = 'sensitivity' AND r.status = 'PASS' "
        "AND EXISTS (SELECT 1 FROM model.sensitivity_point p WHERE p.run_id = r.run_id AND p.sweep_id = %s)",
        (sweep_id,),
    ).fetchone()
    return row[0]


def save_no_speedup_run(conn: psycopg.Connection, result, root: Path, started_at: datetime | None = None) -> int:
    """Store the CN-83 transit variant as one run (command no-speedup): the snapshot, the S00 / S01 / S08
    scenario rows with their hub, flow and linehaul rows, the SW9 points and switch points, every check,
    then PASS or FAIL. The caller commits once (CN-61 pattern)."""
    run_id = start_run(conn, "no-speedup", root, started_at)
    scen, sweep = result.scenarios, result.sweep
    for table, rows in (("param_snapshot", result.snapshot), ("scenario_summary", scen.summary),
                        ("scenario_hub", scen.hubs), ("scenario_flow", scen.flows),
                        ("scenario_linehaul", scen.linehaul), ("sensitivity_point", sweep.points),
                        ("switch_point", sweep.switches), ("solution_check", result.all_checks)):
        if rows:
            write_rows(conn, table, run_id, rows)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def save_kpi_run(conn: psycopg.Connection, result, root: Path, started_at: datetime | None = None) -> int:
    """Store one K29 / K30 run (CN-84, command kpis): snapshot, scenario_kpi rows, checks, PASS or FAIL.
    The caller commits once (CN-61 pattern)."""
    run_id = start_run(conn, "kpis", root, started_at)
    for table, rows in (("param_snapshot", result.snapshot), ("scenario_kpi", result.rows),
                        ("solution_check", result.checks)):
        if rows:
            write_rows(conn, table, run_id, rows)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id


def save_scenario_run(conn: psycopg.Connection, result, root: Path, started_at: datetime | None = None) -> int:
    """Store one scenario run (spec Sec. 14): model.run, the parameter snapshot, one summary row per scenario
    and volume level, its hub, flow and linehaul rows, the identity and robustness checks, then PASS or FAIL.
    The caller commits once (CN-61 pattern)."""
    run_id = start_run(conn, "scenarios", root, started_at)
    for table, rows in (("param_snapshot", result.snapshot), ("scenario_summary", result.summary),
                        ("scenario_hub", result.hubs), ("scenario_flow", result.flows),
                        ("scenario_linehaul", result.linehaul), ("solution_check", result.checks)):
        if rows:
            write_rows(conn, table, run_id, rows)
    finish_run(conn, run_id, "PASS" if result.passed else "FAIL", result.note)
    return run_id
