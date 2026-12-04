"""KPI rows written to the Phase 9 tables (real database, rolled back): every column name and value
produced by hubnet.kpis is accepted by the database rules, for a solved and an infeasible case."""
import pandas as pd
import pytest

from hubnet import db, model_store as ms
from hubnet.config import project_root
from hubnet.kpis import POINT_METRICS, compute_kpis, flow_table, hub_table, linehaul_table, status_fields
from hubnet.optimize.models import ModelData, solve_hub_network


@pytest.fixture
def conn():
    try:
        c = db.connect()
    except Exception as exc:  # no database configured or reachable
        pytest.skip(f"database not available: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def fixture_h():
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["SP", "SP"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["SP"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [100.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))


def _summary_row(data, result, scenario_id, model):
    return {"scenario_id": scenario_id, "volume_level": "observed", "volume": 1.0, "model": model,
            "comparator_id": "S00_status_quo", "change_key": "fixture", "change_value": "H",
            "value_class": "Modeled", **status_fields(result), **compute_kpis(data, result),
            "delta_cost": None, "delta_cost_pct": None,
            "checks_passed": True if result.has_solution else None, "note": None}


def test_kpi_rows_fit_the_scenario_tables(conn):
    data = fixture_h()
    run_id = ms.start_run(conn, "scenarios", project_root())
    m1 = solve_hub_network(data)
    ms.write_rows(conn, "scenario_summary", run_id, [_summary_row(data, m1, "S01_base", "M1")])
    key = {"scenario_id": "S01_base", "volume_level": "observed"}
    ms.write_rows(conn, "scenario_hub", run_id, [{**key, **r} for r in hub_table(data, m1)])
    ms.write_rows(conn, "scenario_flow", run_id, [{**key, **r} for r in flow_table(data, m1)])
    ms.write_rows(conn, "scenario_linehaul", run_id, [{**key, **r} for r in linehaul_table(data, m1, 1000.0)])
    m2 = solve_hub_network(data, service_floor=(7, 0.96))
    ms.write_rows(conn, "scenario_summary", run_id, [_summary_row(data, m2, "S08_service_target", "M2")])
    stored = conn.execute("SELECT scenario_id, status, total_cost, hub_vector FROM model.scenario_summary "
                          "WHERE run_id = %s ORDER BY scenario_id", (run_id,)).fetchall()
    assert stored[0][:2] == ("S01_base", "Optimal") and stored[0][2] == pytest.approx(920.0) and stored[0][3] == "H:S"
    assert stored[1] == ("S08_service_target", "Infeasible", None, None)
    assert conn.execute("SELECT sum(parcel_cost) FROM model.scenario_flow WHERE run_id = %s",
                        (run_id,)).fetchone()[0] == pytest.approx(760.0)


def test_kpi_rows_fit_the_sensitivity_table(conn):
    data = fixture_h()
    run_id = ms.start_run(conn, "sensitivity", project_root())
    rows = []
    for i, m in enumerate((0.5, 1.0, 20.0), start=1):
        r = solve_hub_network(data.scaled("hub_fixed_cost", m))
        k = compute_kpis(data, r)
        rows.append({"sweep_id": "SW2", "point_no": i, "parameter": "hub_fixed_cost_multiplier", "value": m,
                     "value_2": None, "volume": 1.0, "model": "M1", "d_days": None, **status_fields(r),
                     **{c: k[c] for c in POINT_METRICS}, "checks_passed": True, "note": None})
    ms.write_rows(conn, "sensitivity_point", run_id, rows)
    vectors = conn.execute("SELECT value, hub_vector FROM model.sensitivity_point WHERE run_id = %s ORDER BY value",
                           (run_id,)).fetchall()
    assert vectors == [(0.5, "H:S"), (1.0, "H:S"), (20.0, "")]   # F = 2,000 exceeds the 480 the hub saves before F
