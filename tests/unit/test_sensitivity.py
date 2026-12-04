"""Sweeps, the decision map, the SW9 frontier and switch points on Fixture H (spec Sec. 15).

The builder scales Fixture H's volumes (n, w, C_dir, C_last) by V, so the hand values follow from the
Fixture H solution: at V = 0.25 no hub (325 = 1,300 x 0.25); at V = 0.5 both commodities use the hub
(150 + 30 + 175 + 15 + one minimum trip 50 + 100 = 520); at V = 1, M1 = 920.
"""
import pandas as pd
import pytest

from hubnet.config import BaseConfig, SweepSpec, VolumeLevel, load_base, project_root
from hubnet.optimize.models import ModelData, SolverSettings
from hubnet.params import load_parameters
from hubnet.sensitivity import (Built, find_switch_points, run_sweeps, sensitivity_summary, snapshot_rows,
                                solver_settings)

BASE = BaseConfig(600.0, 1e-4, 1, 42, (7,), (VolumeLevel("observed", 1.0, "fixture"), VolumeLevel("scaled", 2.0, "fixture")))


def fixture_h(volume=1.0, min_trips=1.0):
    v = float(volume)
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0 * v, 30.0 * v],
                                  "w": [600.0 * v, 300.0 * v], "c_dir": [900.0 * v, 400.0 * v], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0 * v, 350.0 * v],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=min_trips, d_values=(7,))


def build(volume, overrides):
    return Built(fixture_h(volume, overrides.get("fixture.min_trips", 1.0)), True)


def _spec(sid, kind, parameter, values, level=None, **kw):
    return SweepSpec(sid, kind, parameter, tuple(values), level, **kw)


def _totals(result):
    return [None if p["total_cost"] is None else round(p["total_cost"], 2) for p in result.points]


def test_volume_sweep_finds_the_break_even():
    r = run_sweeps([_spec("SW1", "volume", "volume", (0.25, 0.5, 1.0))], build, BASE)
    assert [p["status"] for p in r.points] == ["Optimal"] * 3
    assert _totals(r) == [325.0, 520.0, 920.0]
    assert [p["hub_vector"] for p in r.points] == ["", "H:S", "H:S"]
    assert r.switches == [{"sweep_id": "SW1", "seq": 1, "value_2": None, "from_value": 0.25, "to_value": 0.5,
                           "from_hubs": "", "to_hubs": "H:S"}]
    assert r.passed and all(c["passed"] for c in r.checks)
    assert any(c["case_kind"] == "identity" and c["check_name"] == "7_all_closed_equals_m0" for c in r.checks)


def test_multiplier_and_parameter_sweeps_run_at_their_volume_level():
    fixed = _spec("SW2", "multiplier", "hub_fixed_cost_multiplier", (0.5, 1.0, 20.0), "observed", target="hub_fixed_cost")
    trips = _spec("SW6", "parameter", "fixture.min_trips", (1.0, 3.0), "observed")
    r = run_sweeps([fixed, trips], build, BASE)
    assert _totals(r) == [870.0, 920.0, 1300.0, 920.0, 990.0]     # 3 minimum trips: both via H, 990
    assert [p["volume"] for p in r.points] == [1.0] * 5
    assert [(s["sweep_id"], s["from_value"], s["to_value"]) for s in r.switches] == [("SW2", 1.0, 20.0)]
    assert [p["point_no"] for p in r.points] == [1, 2, 3, 1, 2]


def test_decision_map_slices_by_fixed_cost():
    dm = _spec("DM1", "decision_map", "volume", (0.25, 1.0), target="hub_fixed_cost", values_2=(1.0, 20.0))
    r = run_sweeps([dm], build, BASE)
    assert [(p["value"], p["value_2"], p["hub_vector"]) for p in r.points] == [
        (0.25, 1.0, ""), (0.25, 20.0, ""), (1.0, 1.0, "H:S"), (1.0, 20.0, "")]
    assert [(s["value_2"], s["from_value"], s["to_value"]) for s in r.switches] == [(1.0, 0.25, 1.0)]


def test_service_frontier_stops_at_the_infeasible_boundary():
    # status quo share within 7 days = 0.6; best achievable 0.9167: 0.60 ... 0.90 solved, 0.95 Infeasible
    sw9 = _spec("SW9", "service_target", "alpha", (), "observed", d_values=(7,), step=0.05)
    r = run_sweeps([sw9], build, BASE)
    assert [p["value"] for p in r.points] == [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]
    assert [p["status"] for p in r.points][-2:] == ["Optimal", "Infeasible"] and r.points[-1]["total_cost"] is None
    assert _totals(r)[:6] == [920.0] * 6 and _totals(r)[6] == pytest.approx(926.67)
    assert all(p["model"] == "M2" and p["d_days"] == 7 for p in r.points)
    assert r.passed                       # an infeasible M2 point is the frontier's boundary, not a problem


def test_an_input_gate_failure_is_an_error_row_and_fails_the_run():
    bad = lambda v, o: Built(None, False, "inputs failed: recon_n")
    r = run_sweeps([_spec("SW1", "volume", "volume", (1.0,))], bad, BASE)
    assert r.points[0]["status"] == "Error" and r.points[0]["total_cost"] is None
    assert r.points[0]["note"] == "inputs failed: recon_n" and not r.passed and "SW1 point 1 Error" in r.note


def test_switch_points_skip_unsolved_points():
    pts = [{"sweep_id": "SW3", "value": v, "value_2": None, "d_days": None, "status": s, "hub_vector": h}
           for v, s, h in ((0.5, "Optimal", "A:S"), (0.75, "NotSolved", None), (1.0, "Optimal", "A:S"),
                           (1.25, "Optimal", ""))]
    assert find_switch_points(pts) == [{"sweep_id": "SW3", "seq": 1, "value_2": None, "from_value": 1.0,
                                        "to_value": 1.25, "from_hubs": "A:S", "to_hubs": ""}]


def test_snapshot_rows_and_solver_settings_come_from_the_config():
    root = project_root()
    params, base = load_parameters(root), load_base(root)
    rows = {r["param_key"]: r for r in snapshot_rows(params, {"hub.rent": 20.3616}, base, {"fit-freight": 116})}
    assert set(params) < set(rows)
    assert rows["hub.rent"]["value"] == 20.3616 and rows["hub.rent"]["is_pointer"]
    assert rows["linehaul.tariff"]["value"] is None
    assert rows["network.l_max_km"]["value"] == 1200.0 and rows["network.l_max_km"]["class"] == "ASM"
    assert rows["volume_level.scaled"]["value"] == 100.0 and rows["source_run.fit-freight"]["value"] == 116.0
    assert solver_settings(base) == SolverSettings()


def test_summary_lines():
    r = run_sweeps([_spec("SW1", "volume", "volume", (0.25, 0.5))], build, BASE)
    lines = sensitivity_summary(r)
    assert lines[0] == "SW1: 2 points (Optimal 2)"
    assert lines[1] == "  switch: 0.25 -> 0.5: [no hub] -> [H:S]"
    assert lines[2].startswith("Checks: ") and "2 points in" in lines[2]
