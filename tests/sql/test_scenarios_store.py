"""A scenario run stored whole (real database, rolled back): summary, hub, flow, linehaul rows and checks,
with a NotApplicable case and its note accepted by the status rules."""
import pandas as pd
import pytest

from hubnet import db, model_store as ms
from hubnet.config import BaseConfig, ScenarioSpec, VolumeLevel, project_root
from hubnet.optimize.models import ModelData
from hubnet.scenarios import Case, run_scenarios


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


def build(volume, growth, overrides):
    v = float(volume)
    return Case(ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["SP", "SP"], "n": [60.0 * v, 30.0 * v],
                                  "w": [600.0 * v, 300.0 * v], "c_dir": [900.0 * v, 400.0 * v], "p_7": [0.5, 0.8]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0 * v, 350.0 * v],
                             "p_7": [0.9, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["SP"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=overrides.get("fixture.min_trips", 1.0), d_values=(7,)),
        True, None, 1000.0)


SPECS = {s.scenario_id: s for s in (
    ScenarioSpec("S00_status_quo", "M0", None, None, None, "fixture"),
    ScenarioSpec("S01_base", "M1", "S00_status_quo", "hubs_allowed", True, "fixture"),
    ScenarioSpec("S06_busiest_hub_down", "M1", "S01_base", "close_busiest_hub", True, "fixture"),
    ScenarioSpec("S08_service_target", "M2", "S01_base", "service_target", (7, 0.03), "fixture"))}


def test_save_scenario_run_stores_every_case(conn):
    base = BaseConfig(600.0, 1e-4, 1, 42, (7,), (VolumeLevel("observed", 0.25, "fixture"),
                                                 VolumeLevel("scaled", 1.0, "fixture")))
    snapshot = [{"param_key": "solver.seed", "value": 42.0, "low": None, "high": None, "unit": "seed",
                 "class": "CFG", "source": "fixture", "is_pointer": False}]
    result = run_scenarios(SPECS, build, base, snapshot, robustness=[("loose", {"fixture.min_trips": 1.0})])
    run_id = ms.save_scenario_run(conn, result, project_root())

    def one(q):
        return conn.execute(q, (run_id,)).fetchone()
    assert one("SELECT command, status, note FROM model.run WHERE run_id = %s") == ("scenarios", "PASS", "all cases checked")
    assert one("SELECT count(*), count(total_cost) FROM model.scenario_summary WHERE run_id = %s") == (8, 7)
    assert one("SELECT status, total_cost FROM model.scenario_summary WHERE run_id = %s "
               "AND scenario_id = 'S06_busiest_hub_down' AND volume_level = 'observed'") == ("NotApplicable", None)
    assert one("SELECT round(total_cost::numeric, 2), round(delta_cost::numeric, 2), hub_vector FROM model.scenario_summary "
               "WHERE run_id = %s AND scenario_id = 'S01_base' AND volume_level = 'scaled'") == (920, -380, "H:S")
    assert one("SELECT value_class, comparator_id, change_value FROM model.scenario_summary WHERE run_id = %s "
               "AND scenario_id = 'S08_service_target' AND volume_level = 'observed'") == ("Scenario", "S01_base", "D = 7 days, S01 share + 0.03")
    assert one("SELECT count(*) FROM model.scenario_hub WHERE run_id = %s") == (len(result.hubs),)
    assert one("SELECT count(*) FROM model.scenario_flow WHERE run_id = %s") == (len(result.flows),)
    assert one("SELECT count(*) FROM model.scenario_linehaul WHERE run_id = %s") == (len(result.linehaul),)
    assert one("SELECT count(*), bool_and(passed) FROM model.solution_check WHERE run_id = %s") == (len(result.checks), True)
    assert one("SELECT count(*) FROM model.solution_check WHERE run_id = %s AND case_kind = 'robustness'") == (2,)
    assert one("SELECT count(*) FROM model.param_snapshot WHERE run_id = %s") == (1,)
