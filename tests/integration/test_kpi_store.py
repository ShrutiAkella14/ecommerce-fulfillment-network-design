"""CN-84 storage on the TEST database (Phase 11, step 19d): model.run accepts the kpis command, save_kpi_run
writes the snapshot, the K29 / K30 rows and the checks as one run of its own, and a source case that was not
solved refuses a KPI row. Every row is rolled back."""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from hubnet import db
from hubnet.config import project_root
from hubnet.model_store import finish_run, latest_pass_run, save_kpi_run, start_run
from hubnet.route_kpis import RouteKpiResult

REPO = project_root(Path(__file__).parent)
SOLVED = {"total_cost": 100.0, "direct_cost": 60.0, "last_leg_cost": 20.0, "first_mile_handling_cost": 5.0,
          "linehaul_cost": 10.0, "fixed_cost": 5.0, "shipments": 10.0, "billable_kg": 50.0, "cost_per_shipment": 10.0,
          "cost_per_kg": 2.0, "n_hubs_s": 1, "n_hubs_l": 0, "hub_vector": "H_SP:S", "hub_share_shipments": 0.5,
          "hub_share_kg": 0.5, "checks_passed": True}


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


def _source(conn, status: str = "Optimal") -> int:
    run_id = start_run(conn, "scenarios", REPO)
    row = {"run_id": run_id, "scenario_id": "S01_base", "volume_level": "scaled", "volume": 100.0, "model": "M1",
           "value_class": "Modeled", "status": status, **(SOLVED if status == "Optimal" else {})}
    conn.execute(f"INSERT INTO model.scenario_summary ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
                 list(row.values()))
    finish_run(conn, run_id, "PASS")
    return run_id


def _result(source: int) -> RouteKpiResult:
    return RouteKpiResult(
        rows=[{"source_run_id": source, "scenario_id": "S01_base", "volume_level": "scaled", "shipments": 10.0,
               "actual_kg": 40.0, "mean_lead_days": 9.6, "tonne_km": 104.0, "avg_haul_km": 1485.7}],
        checks=[{"case_kind": "identity", "case_id": f"{source}:S01_base@scaled", "check_name": name, "passed": True,
                 "detail": None} for name in ("flows_add_up_to_stored_shipments", "service_recomputed_equals_stored")],
        snapshot=[{"param_key": "source_run.scenarios", "value": float(source), "low": None, "high": None,
                   "unit": "run_id", "class": "CFG", "source": "latest PASS run", "is_pointer": False}])


def test_kpi_run_is_stored_as_a_run_of_its_own(conn):
    source = _source(conn)
    run_id = save_kpi_run(conn, _result(source), REPO)
    assert latest_pass_run(conn, "kpis") == run_id and latest_pass_run(conn, "scenarios") == source
    assert conn.execute("SELECT status, note FROM model.run WHERE run_id = %s", (run_id,)).fetchone() == (
        "PASS", "all cases checked")
    assert conn.execute("SELECT source_run_id, mean_lead_days, tonne_km FROM model.scenario_kpi WHERE run_id = %s",
                        (run_id,)).fetchall() == [(source, 9.6, 104.0)]
    assert conn.execute("SELECT count(*) FROM model.solution_check WHERE run_id = %s", (run_id,)).fetchone() == (2,)
    assert conn.execute("SELECT count(*) FROM model.param_snapshot WHERE run_id = %s", (run_id,)).fetchone() == (1,)


def test_failed_check_makes_a_fail_run(conn):
    source = _source(conn)
    result = _result(source)
    result.checks[1]["passed"] = False
    run_id = save_kpi_run(conn, result, REPO)
    status, note = conn.execute("SELECT status, note FROM model.run WHERE run_id = %s", (run_id,)).fetchone()
    assert status == "FAIL" and note == f"1 problem(s): {source}:S01_base@scaled service_recomputed_equals_stored"
    assert latest_pass_run(conn, "kpis") != run_id


def test_kpi_row_for_an_unknown_or_unsolved_case_is_refused(conn):
    conn.execute("SAVEPOINT bad")
    with pytest.raises(psycopg.errors.CheckViolation, match="found NotSolved"):
        save_kpi_run(conn, _result(_source(conn, "NotSolved")), REPO)
    conn.execute("ROLLBACK TO SAVEPOINT bad")
    with pytest.raises(psycopg.errors.CheckViolation, match="found none"):
        save_kpi_run(conn, _result(10**9), REPO)
