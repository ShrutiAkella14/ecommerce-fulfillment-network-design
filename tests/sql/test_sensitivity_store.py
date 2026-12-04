"""A sensitivity run stored whole (real database, rolled back): points, checks, switch points, snapshot."""
import pandas as pd
import pytest

from hubnet import db, model_store as ms
from hubnet.config import BaseConfig, SweepSpec, VolumeLevel, project_root
from hubnet.optimize.models import ModelData
from hubnet.sensitivity import Built, run_sweeps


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


def _build(volume, overrides):
    v = float(volume)
    return Built(ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["SP", "SP"], "n": [60.0 * v, 30.0 * v],
                                  "w": [600.0 * v, 300.0 * v], "c_dir": [900.0 * v, 400.0 * v], "p_7": [0.5, 0.8]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0 * v, 350.0 * v],
                             "p_7": [0.9, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["SP"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,)), True)


def test_save_sensitivity_run_stores_points_checks_switches_and_snapshot(conn):
    base = BaseConfig(600.0, 1e-4, 1, 42, (7,), (VolumeLevel("observed", 1.0, "fixture"),))
    specs = [SweepSpec("SW1", "volume", "volume", (0.25, 0.5, 1.0), None),
             SweepSpec("SW9", "service_target", "alpha", (), "observed", d_values=(7,), step=0.05)]
    snapshot = [{"param_key": "solver.seed", "value": 42.0, "low": None, "high": None, "unit": "seed",
                 "class": "CFG", "source": "config/base.yaml", "is_pointer": False}]
    result = run_sweeps(specs, _build, base, snapshot)
    run_id = ms.save_sensitivity_run(conn, result, project_root())
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.sensitivity_point WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.sensitivity_point WHERE run_id = %(r)s AND status = 'Infeasible'),
                  (SELECT count(*) FROM model.switch_point WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.param_snapshot WHERE run_id = %(r)s),
                  (SELECT bool_and(passed) FROM model.solution_check WHERE run_id = %(r)s)""", {"r": run_id}).fetchone()
    assert counts == (11, 1, 1, 1, True)              # SW1 3 points + SW9 8 points; one SW1 switch
    assert conn.execute("SELECT command, status FROM model.run WHERE run_id = %s",
                        (run_id,)).fetchone() == ("sensitivity", "PASS")
