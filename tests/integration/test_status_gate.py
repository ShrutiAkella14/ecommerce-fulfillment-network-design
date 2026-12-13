"""Status gate audit (Phase 10, step 18i; CN-82): no cost, KPI or child result row for a solve that is not
Optimal or Feasible. Runs on the TEST database: installs the model DDL there (idempotent) and checks every
gate with rows that are rolled back.
"""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from hubnet import db
from hubnet.config import project_root

REPO = project_root(Path(__file__).parent)
UNSOLVED = ("Infeasible", "NotSolved", "Error", "NotApplicable")

SOLVED_COSTS = {"total_cost": 100.0, "direct_cost": 60.0, "last_leg_cost": 20.0, "first_mile_handling_cost": 5.0,
                "linehaul_cost": 10.0, "fixed_cost": 5.0, "shipments": 10.0, "billable_kg": 50.0,
                "cost_per_shipment": 10.0, "cost_per_kg": 2.0, "n_hubs_s": 1, "n_hubs_l": 0, "hub_vector": "H_SP:S",
                "hub_share_shipments": 0.5, "hub_share_kg": 0.5, "checks_passed": True}
CHILDREN = {
    "scenario_hub": {"hub_id": "H_SP", "size": "S", "fixed_cost": 5.0, "capacity_parcels": 100.0,
                     "throughput_parcels": 5.0, "throughput_kg": 25.0, "utilization": 0.05},
    "scenario_flow": {"flow_id": "k1", "route": "H_SP", "hub_id": "H_SP", "share": 1.0, "shipments": 5.0,
                      "billable_kg": 25.0, "parcel_cost": 20.0},
    "scenario_linehaul": {"origin_state": "SP", "hub_id": "H_SP", "trips": 1.0, "billable_kg": 25.0,
                          "truck_fill": 0.1, "trip_cost": 10.0, "lane_cost": 10.0},
}


@pytest.fixture(scope="module")
def ddl(test_db):
    with db.connect() as conn:
        assert conn.execute("select current_database()").fetchone()[0] == test_db
        db.execute_file(conn, REPO / "sql" / "00_schemas.sql")
        db.execute_file(conn, REPO / "sql" / "70_model" / "70_model_tables.sql")
        conn.commit()
    return test_db


@pytest.fixture
def conn(ddl):
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


def _insert(conn, table: str, row: dict) -> None:
    cols = ", ".join(row)
    marks = ", ".join(["%s"] * len(row))
    conn.execute(f"INSERT INTO model.{table} ({cols}) VALUES ({marks})", list(row.values()))


def _run(conn) -> int:
    return conn.execute("INSERT INTO model.run (command, hubnet_version, status) VALUES ('scenarios', 'test', 'PASS') "
                        "RETURNING run_id").fetchone()[0]


def _scenario(conn, run_id: int, status: str, costs: dict | None = None, sid: str = "S01_base") -> dict:
    key = {"run_id": run_id, "scenario_id": sid, "volume_level": "scaled"}
    row = {**key, "volume": 100.0, "model": "M1", "value_class": "Scenario", "status": status,
           "note": "test" if status == "NotApplicable" else None, **(costs or {})}
    _insert(conn, "scenario_summary", row)
    return key


def _rejected(conn, call) -> str:
    conn.execute("SAVEPOINT gate")
    with pytest.raises(psycopg.errors.CheckViolation) as info:
        call()
    conn.execute("ROLLBACK TO SAVEPOINT gate")
    return str(info.value)


@pytest.mark.parametrize("status", UNSOLVED)
def test_unsolved_scenario_row_cannot_carry_a_cost(conn, status):
    run_id = _run(conn)
    _rejected(conn, lambda: _scenario(conn, run_id, status, {"total_cost": 1.0}))
    _rejected(conn, lambda: _scenario(conn, run_id, status, {"hub_vector": "H_SP:S"}))
    _scenario(conn, run_id, status)                                        # without metrics it is accepted


@pytest.mark.parametrize("status", ("Optimal", "Feasible"))
def test_solved_scenario_row_needs_every_cost_part(conn, status):
    run_id = _run(conn)
    partial = {k: v for k, v in SOLVED_COSTS.items() if k != "linehaul_cost"}
    _rejected(conn, lambda: _scenario(conn, run_id, status, partial))
    _scenario(conn, run_id, status, SOLVED_COSTS)


@pytest.mark.parametrize("status", ("Infeasible", "NotSolved", "Error"))
def test_unsolved_sensitivity_point_cannot_carry_a_cost(conn, status):
    run_id = _run(conn)
    point = {"run_id": run_id, "sweep_id": "SW1", "point_no": 1, "parameter": "volume", "value": 1.0,
             "volume": 1.0, "model": "M1", "status": status}
    _rejected(conn, lambda: _insert(conn, "sensitivity_point", {**point, "total_cost": 1.0}))
    _insert(conn, "sensitivity_point", point)


@pytest.mark.parametrize("table", sorted(CHILDREN))
@pytest.mark.parametrize("status", UNSOLVED)
def test_child_row_needs_a_solved_parent(conn, table, status):
    run_id = _run(conn)
    key = _scenario(conn, run_id, status)
    message = _rejected(conn, lambda: _insert(conn, table, {**key, **CHILDREN[table]}))
    assert f"status gate: model.{table} row for S01_base at scaled" in message and f"found {status}" in message


@pytest.mark.parametrize("table", sorted(CHILDREN))
def test_child_row_under_a_solved_parent_is_accepted_and_pins_its_status(conn, table):
    run_id = _run(conn)
    key = _scenario(conn, run_id, "Optimal", SOLVED_COSTS)
    _insert(conn, table, {**key, **CHILDREN[table]})
    message = _rejected(conn, lambda: conn.execute(
        "UPDATE model.scenario_summary SET status = 'NotSolved', " + ", ".join(f"{c} = NULL" for c in SOLVED_COSTS
                                                                               if c not in ("shipments", "billable_kg"))
        + " WHERE run_id = %s", (run_id,)))
    assert "has child rows, so its status cannot become NotSolved" in message
    other = _scenario(conn, run_id, "Optimal", SOLVED_COSTS, sid="S02_demand_low")
    conn.execute("UPDATE model.scenario_summary SET total_cost = total_cost WHERE (run_id, scenario_id) = (%s, %s)",
                 (run_id, other["scenario_id"]))                           # an update that keeps the status is fine


def test_every_status_table_has_both_gates(conn):
    """Any model table with a solver status column must carry the two CHECKs (no metric unless solved, every
    core metric when solved), so a future result table cannot skip the rule unnoticed."""
    tables = [r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.columns WHERE table_schema = 'model' AND column_name = 'status' "
        "AND table_name <> 'run' ORDER BY 1").fetchall()]
    assert tables == ["scenario_summary", "sensitivity_point"]
    for table in tables:
        checks = [r[0] for r in conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'c'",
            (f"model.{table}",)).fetchall()]
        assert any("num_nonnulls" in c and "Optimal" in c for c in checks), table
        assert any("num_nulls" in c and "Optimal" in c for c in checks), table
    triggers = {(r[0], r[1]) for r in conn.execute(
        "SELECT tgrelid::regclass::text, tgname FROM pg_trigger WHERE NOT tgisinternal "
        "AND tgrelid::regclass::text LIKE 'model.%'").fetchall()}
    assert triggers == {(f"model.{t}", "trg_status_gate") for t in (*CHILDREN, "scenario_summary", "scenario_kpi")} | {
        ("model.final_run", "trg_final_run_is_pass"), ("model.run", "trg_frozen_run_stays_pass")}   # Phase 12 freeze guards


KPI = {"shipments": 10.0, "actual_kg": 40.0, "mean_lead_days": 9.5, "tonne_km": 12.0, "avg_haul_km": 300.0}


def _kpi_run(conn) -> int:
    return conn.execute("INSERT INTO model.run (command, hubnet_version, status) VALUES ('kpis', 'test', 'PASS') "
                        "RETURNING run_id").fetchone()[0]


@pytest.mark.parametrize("status", UNSOLVED)
def test_kpi_row_needs_a_solved_source_case(conn, status):
    """CN-84: K29 / K30 rows (their own run) only for an Optimal or Feasible scenario case of the source run."""
    source = _run(conn)
    key = _scenario(conn, source, status)
    row = {"run_id": _kpi_run(conn), "source_run_id": source, "scenario_id": key["scenario_id"],
           "volume_level": key["volume_level"], **KPI}
    message = _rejected(conn, lambda: _insert(conn, "scenario_kpi", row))
    assert "status gate: model.scenario_kpi row for S01_base at scaled" in message and f"found {status}" in message


def test_kpi_row_under_a_solved_case_is_accepted_and_pins_its_status(conn):
    source = _run(conn)
    key = _scenario(conn, source, "Optimal", SOLVED_COSTS)
    _insert(conn, "scenario_kpi", {"run_id": _kpi_run(conn), "source_run_id": source, "scenario_id": key["scenario_id"],
                                   "volume_level": key["volume_level"], **KPI})
    message = _rejected(conn, lambda: conn.execute(
        "UPDATE model.scenario_summary SET status = 'NotSolved', " + ", ".join(f"{c} = NULL" for c in SOLVED_COSTS
                                                                               if c not in ("shipments", "billable_kg"))
        + " WHERE run_id = %s", (source,)))
    assert "has child rows, so its status cannot become NotSolved" in message
