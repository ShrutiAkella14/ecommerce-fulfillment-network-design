"""Step 17e: the M2 warm start (fastest-route plan) and the wall-clock stop on CBC, on Fixture H.

Fixture H at D = 7: direct p 0.50 / 0.80, via H 0.90 / 0.95, so the fastest plan sends both commodities
via H: 90 parcels, 900 kg = 1.8 trips at 500 kg per trip, share within 7 days (54 + 28.5) / 90 = 0.9167.
"""
import subprocess

import pandas as pd
import pytest
from pulp.apis import coin_api

from hubnet.config import BaseConfig, ScenarioSpec, VolumeLevel
from hubnet.optimize.models import ModelData, SolverSettings, TimedCBC, fastest_plan, solve_hub_network
from hubnet.scenarios import Case, run_scenarios


def fixture_h(hubs=None):
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=hubs if hubs is not None else pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0],
                                                         "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))


def test_fastest_plan_hand_values():
    p = fastest_plan(fixture_h(), 7)
    assert p["hubs"] == {"H": "S"} and p["lanes"] == {("O", "H"): pytest.approx(1.8)}
    assert p["service"] == pytest.approx((60 * 0.9 + 30 * 0.95) / 90)
    assert p["hub"].to_dict() == {("k1", "H"): 1.0, ("k2", "H"): 1.0} and list(p["direct"]) == [0.0, 0.0]


def test_fastest_plan_respects_adoption_closure_and_sizes():
    half = fastest_plan(fixture_h(), 7, adoption=0.5)
    assert half["lanes"] == {("O", "H"): 1.0}                                    # 450 kg < one minimum trip
    assert half["service"] == pytest.approx((60 * 0.7 + 30 * 0.875) / 90)          # 0.7583
    closed = fastest_plan(fixture_h(), 7, forced_closed=("H",))
    assert closed["hubs"] == {} and closed["lanes"] == {} and closed["service"] == pytest.approx(0.6)
    two = pd.DataFrame({"hub_id": ["H", "H"], "size": ["S", "L"], "fixed_cost": [100.0, 300.0],
                        "capacity_parcels": [50.0, 1000.0]})
    assert fastest_plan(fixture_h(two), 7)["hubs"] == {"H": "L"}                   # S cannot hold 90 parcels
    assert fastest_plan(fixture_h(two.iloc[:1]), 7) is None                       # no size holds 90 parcels


CBC = SolverSettings(name="cbc")


def test_m2_uses_the_warm_start_and_keeps_its_optimum():
    m2 = solve_hub_network(fixture_h(), service_floor=(7, 0.9), settings=CBC)
    assert m2.is_optimal and m2.objective == pytest.approx(926.6667, abs=1e-3)
    assert m2.settings["warm_start"] is True and m2.settings["hard_stop"] is False
    m1 = solve_hub_network(fixture_h(), settings=CBC)
    assert m1.objective == pytest.approx(920.0) and m1.settings["warm_start"] is False
    above = solve_hub_network(fixture_h(), service_floor=(7, 0.95), settings=CBC)  # above the 0.9167 ceiling
    assert above.status == "Infeasible" and above.settings["warm_start"] is False


def test_wall_clock_stop_reports_not_solved_and_restores_subprocess():
    s = SolverSettings(time_limit_s=0.0001, hard_stop_grace_s=0.0, name="cbc")
    assert isinstance(s.solver(), TimedCBC) and s.solver().wall_limit_s == pytest.approx(0.0001)
    r = solve_hub_network(fixture_h(), settings=s)
    assert (r.status, r.objective, r.costs, r.sol_status) == ("NotSolved", None, {}, None)
    assert r.settings["hard_stop"] is True
    assert coin_api.subprocess is subprocess


def test_a_stopped_scenario_has_no_cost_and_fails_the_run():
    base = BaseConfig(0.0001, 1e-4, 1, 42, (7,), (VolumeLevel("scaled", 1.0, "fixture"),))
    specs = {s.scenario_id: s for s in (ScenarioSpec("S00_status_quo", "M0", None, None, None, "fixture"),
                                        ScenarioSpec("S01_base", "M1", "S00_status_quo", "hubs_allowed", True, "fixture"))}
    r = run_scenarios(specs, lambda v, g, o: Case(fixture_h(), True, None, 1000.0), base,
                      settings=SolverSettings(time_limit_s=0.0001, hard_stop_grace_s=0.0, name="cbc"))
    s00, s01 = r.summary
    assert s00["status"] == "Optimal" and s00["total_cost"] == pytest.approx(1300.0)
    assert (s01["status"], s01["total_cost"]) == ("NotSolved", None)
    assert s01["note"] == "solver stopped at the wall-clock limit (0.0001 s)"
    assert not r.passed and "S01_base@scaled NotSolved" in r.note
