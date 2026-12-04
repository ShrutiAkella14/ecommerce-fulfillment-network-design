"""Scenarios S00-S09 on Fixture H at two volume levels (spec Sec. 14; hand values).

Fixture H scales with V (n, w, C_dir, C_last); growth low / central / high = 0.5 / 1 / 2 x V. Scaled
level V = 1: M0 1,300; M1 920 (k1 via H). Observed level V = 0.25: no hub pays (M1 = M0 = 325).
"""
import pandas as pd
import pytest

from hubnet.config import BaseConfig, ScenarioSpec, VolumeLevel
from hubnet.optimize.models import ModelData
from hubnet.scenarios import Case, busiest_hub, run_scenarios, scenario_summary, value_class

BASE = BaseConfig(600.0, 1e-4, 1, 42, (7,), (VolumeLevel("observed", 0.25, "fixture"), VolumeLevel("scaled", 1.0, "fixture")))
SCALED = BaseConfig(600.0, 1e-4, 1, 42, (7,), (VolumeLevel("scaled", 1.0, "fixture"),))
GROWTH = {"low": 0.5, "central": 1.0, "high": 2.0}


def fixture_h(v, min_trips=1.0, fixed=100.0):
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0 * v, 30.0 * v],
                                  "w": [600.0 * v, 300.0 * v], "c_dir": [900.0 * v, 400.0 * v], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0 * v, 350.0 * v],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [fixed], "capacity_parcels": [1000.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=min_trips, d_values=(7,))


def build(volume, growth, overrides):
    v = float(volume) * GROWTH[growth]
    return Case(fixture_h(v, overrides.get("fixture.min_trips", 1.0), overrides.get("fixture.fixed", 100.0)),
                True, None, 1000.0)


def specs():
    def s(sid, model, comp=None, key=None, value=None):
        return ScenarioSpec(sid, model, comp, key, value, "fixture")
    out = [s("S00_status_quo", "M0"), s("S01_base", "M1", "S00_status_quo", "hubs_allowed", True),
           s("S02_demand_low", "M1", "S01_base", "growth_case", "low"),
           s("S03_demand_high", "M1", "S01_base", "growth_case", "high"),
           s("S04_parcel_rate_up_20", "M1", "S01_base", "parcel_freight_multiplier", 1.5),
           s("S05_linehaul_rate_up_20", "M1", "S01_base", "trip_cost_multiplier", 2.0),
           s("S06_busiest_hub_down", "M1", "S01_base", "close_busiest_hub", True),
           s("S07_partial_adoption_50", "M1", "S01_base", "adoption", 0.5),
           s("S08_service_target", "M2", "S01_base", "service_target", (7, 0.03)),
           s("S09_frequency_daily", "M1", "S01_base", "fixture.min_trips", 3.0)]
    return {x.scenario_id: x for x in out}


def _row(result, sid, level):
    return next(s for s in result.summary if s["scenario_id"] == sid and s["volume_level"] == level)


@pytest.fixture(scope="module")
def result():
    return run_scenarios(specs(), build, BASE, robustness=[("loose", {"fixture.min_trips": 1.0})])


def test_scaled_level_hand_values(result):
    want = {"S00_status_quo": (1300.0, ""), "S01_base": (920.0, "H:S"), "S02_demand_low": (520.0, "H:S"),
            "S03_demand_high": (1740.0, "H:S"), "S04_parcel_rate_up_20": (1255.0, "H:S"),
            "S05_linehaul_rate_up_20": (980.0, "H:S"), "S06_busiest_hub_down": (1300.0, ""),
            "S07_partial_adoption_50": (1170.0, "H:S"), "S08_service_target": (926.0, "H:S"),
            "S09_frequency_daily": (990.0, "H:S")}
    for sid, (cost, hubs) in want.items():
        r = _row(result, sid, "scaled")
        assert (r["status"], r["hub_vector"]) == ("Optimal", hubs), sid
        assert r["total_cost"] == pytest.approx(cost, abs=1e-3), sid
    s01 = _row(result, "S01_base", "scaled")
    assert (s01["delta_cost"], s01["comparator_id"]) == (pytest.approx(-380.0), "S00_status_quo")
    assert s01["delta_cost_pct"] == pytest.approx(-380 / 1300)
    assert _row(result, "S03_demand_high", "scaled")["delta_cost"] == pytest.approx(820.0)
    assert _row(result, "S06_busiest_hub_down", "scaled")["note"] == "closed H"
    s08 = _row(result, "S08_service_target", "scaled")
    assert s08["model"] == "M2" and s08["service_7"] == pytest.approx((60 * 0.9 + 30 * 0.8) / 90 + 0.03, abs=1e-6)
    assert s08["note"] == "service floor: share within 7 days >= 0.896667"


def test_observed_level_hand_values(result):
    want = {"S00_status_quo": 325.0, "S01_base": 325.0, "S02_demand_low": 162.5, "S03_demand_high": 520.0,
            "S04_parcel_rate_up_20": 416.25, "S05_linehaul_rate_up_20": 325.0, "S07_partial_adoption_50": 325.0,
            "S08_service_target": 335.0, "S09_frequency_daily": 325.0}
    for sid, cost in want.items():
        assert _row(result, sid, "observed")["total_cost"] == pytest.approx(cost, abs=1e-3), sid
    assert _row(result, "S01_base", "observed")["hub_vector"] == ""
    assert _row(result, "S04_parcel_rate_up_20", "observed")["hub_vector"] == "H:S"     # the shock opens the hub
    assert _row(result, "S08_service_target", "observed")["hub_vector"] == "H:S"        # so does the promise
    s06 = _row(result, "S06_busiest_hub_down", "observed")
    assert s06["status"] == "NotApplicable" and s06["total_cost"] is None and s06["delta_cost"] is None
    assert "opens no hub" in s06["note"]


def test_labels_child_rows_and_checks(result):
    assert [r["value_class"] for r in result.summary if r["volume_level"] == "observed"] == ["Modeled"] * 4 + ["Scenario"] * 6
    assert {r["value_class"] for r in result.summary if r["volume_level"] == "scaled"} == {"Scenario"}
    assert value_class("S01_base", "observed") == "Modeled" and value_class("S04_parcel_rate_up_20", "observed") == "Scenario"
    assert [r for r in result.hubs if (r["scenario_id"], r["volume_level"]) == ("S01_base", "scaled")] == [
        {"scenario_id": "S01_base", "volume_level": "scaled", "hub_id": "H", "size": "S", "fixed_cost": 100.0,
         "capacity_parcels": 1000.0, "throughput_parcels": 60.0, "throughput_kg": 600.0, "utilization": 0.06}]
    lanes = [r for r in result.linehaul if (r["scenario_id"], r["volume_level"]) == ("S01_base", "scaled")]
    assert len(lanes) == 1 and lanes[0]["trips"] == pytest.approx(1.2) and lanes[0]["truck_fill"] == pytest.approx(0.5)
    flows = [r for r in result.flows if (r["scenario_id"], r["volume_level"]) == ("S00_status_quo", "scaled")]
    assert sum(f["parcel_cost"] for f in flows) == pytest.approx(1300.0)
    solved = [r for r in result.summary if r["total_cost"] is not None]
    assert len(solved) == 19 and all(r["checks_passed"] for r in solved)
    kinds = {c["case_kind"] for c in result.checks}
    assert kinds == {"scenario", "identity", "robustness"} and all(c["passed"] for c in result.checks)
    assert result.passed and result.note == "all cases checked"


def test_robustness_failure_fails_the_run():
    r = run_scenarios(specs(), build, SCALED, robustness=[("dear_hub", {"fixture.fixed": 1000.0})])
    rob = {c["case_id"]: c for c in r.checks if c["case_kind"] == "robustness"}
    bad = rob["S01_base@scaled#dear_hub"]
    assert not bad["passed"] and "hubs [] vs [H:S]" in bad["detail"]
    assert not r.passed and "S01_base@scaled#dear_hub" in r.note


def test_an_input_failure_is_an_error_row_and_fails_the_run():
    def failing(volume, growth, overrides):
        c = build(volume, growth, overrides)
        return c if growth != "high" else Case(c.data, False, "inputs failed: recon_kg")
    r = run_scenarios(specs(), failing, SCALED)
    s03 = _row(r, "S03_demand_high", "scaled")
    assert (s03["status"], s03["total_cost"], s03["note"]) == ("Error", None, "inputs failed: recon_kg")
    assert not r.passed and "S03_demand_high@scaled Error" in r.note


def test_busiest_hub_and_summary(result):
    assert busiest_hub([]) is None
    assert busiest_hub([{"hub_id": "B", "throughput_parcels": 5.0}, {"hub_id": "A", "throughput_parcels": 5.0},
                        {"hub_id": "C", "throughput_parcels": 2.0}]) == "A"
    lines = scenario_summary(result)
    assert lines[0] == "observed (V = 0.25):" and "NotApplicable" in lines[7]
    assert any(line.startswith("  S01_base") and "-29.23% vs S00_status_quo [H:S]" in line for line in lines)
    assert lines[-1].startswith("Checks: ") and "20 cases" in lines[-1]
