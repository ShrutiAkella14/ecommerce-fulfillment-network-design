"""KPIs and row builders on Fixture H (spec Sec. 16): the values follow from the hand solution M1 = 920."""
import pandas as pd
import pytest

from hubnet.config import MULTIPLIER_TARGETS
from hubnet.kpis import (POINT_METRICS, SUMMARY_METRICS, check_table, compute_kpis, flow_table, hub_table,
                         hub_vector, linehaul_table, status_fields)
from hubnet.optimize.models import SCALE_TARGETS, ModelData, ModelDataError, evaluate_status_quo, solve_hub_network


def fixture_h():
    """One origin O, one hub H (fixed 100, capacity 100 parcels); M1 = 920 (docs/model_formulation.md Sec. 10)."""
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [100.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))


def test_kpis_of_the_hand_solution():
    data = fixture_h()
    m1 = solve_hub_network(data)
    k = compute_kpis(data, m1)
    assert k["total_cost"] == pytest.approx(920.0)
    assert (k["direct_cost"], k["last_leg_cost"], k["first_mile_handling_cost"], k["linehaul_cost"],
            k["fixed_cost"]) == pytest.approx((400.0, 300.0, 60.0, 60.0, 100.0))
    assert (k["shipments"], k["billable_kg"]) == (90.0, 900.0)
    assert k["cost_per_shipment"] == pytest.approx(920 / 90) and k["cost_per_kg"] == pytest.approx(920 / 900)
    assert (k["n_hubs_s"], k["n_hubs_l"], k["hub_vector"]) == (1, 0, "H:S")
    assert k["hub_share_shipments"] == pytest.approx(60 / 90) and k["hub_share_kg"] == pytest.approx(600 / 900)
    assert k["service_7"] == pytest.approx((60 * 0.9 + 30 * 0.8) / 90) and k["service_5"] is None
    assert set(SUMMARY_METRICS) <= set(k) and set(POINT_METRICS) < set(SUMMARY_METRICS)
    assert status_fields(m1) == {"status": "Optimal", "sol_status": 1, "mip_gap": m1.settings["mip_gap"],
                                 "solve_seconds": m1.seconds}
    assert 0 <= m1.settings["mip_gap"] <= 1e-4                                  # HiGHS gap (CN-80)


def test_child_rows_add_up_to_the_total():
    data = fixture_h()
    m1 = solve_hub_network(data)
    hubs, flows, lanes = hub_table(data, m1), flow_table(data, m1), linehaul_table(data, m1, payload_kg=1000.0)
    assert hubs == [{"hub_id": "H", "size": "S", "fixed_cost": 100.0, "capacity_parcels": 100.0,
                     "throughput_parcels": pytest.approx(60.0), "throughput_kg": pytest.approx(600.0),
                     "utilization": pytest.approx(0.6)}]
    by_flow = {(r["flow_id"], r["route"]): r for r in flows}
    assert set(by_flow) == {("k1", "H"), ("k2", "direct")}
    assert by_flow[("k1", "H")]["parcel_cost"] == pytest.approx(300 + 60)       # C_last + (c_fm + c_hd) x n
    assert by_flow[("k2", "direct")]["parcel_cost"] == pytest.approx(400) and by_flow[("k2", "direct")]["hub_id"] is None
    assert lanes == [{"origin_state": "O", "hub_id": "H", "trips": pytest.approx(1.2), "billable_kg": pytest.approx(600.0),
                      "truck_fill": pytest.approx(600 / (1.2 * 1000)), "trip_cost": 50.0, "lane_cost": pytest.approx(60.0)}]
    total = sum(r["parcel_cost"] for r in flows) + sum(r["lane_cost"] for r in lanes) + sum(r["fixed_cost"] for r in hubs)
    assert total == pytest.approx(compute_kpis(data, m1)["total_cost"])


def test_status_quo_has_no_hubs_and_unsolved_results_carry_nothing():
    data = fixture_h()
    m0 = evaluate_status_quo(data)
    k0 = compute_kpis(data, m0)
    assert k0["total_cost"] == 1300.0 and k0["hub_vector"] == "" and k0["hub_share_shipments"] == 0.0
    assert hub_table(data, m0) == [] and linehaul_table(data, m0, 1000.0) == [] and len(flow_table(data, m0)) == 2
    infeasible = solve_hub_network(data, service_floor=(7, 0.96))
    k = compute_kpis(data, infeasible)
    assert infeasible.status == "Infeasible" and all(k[c] is None for c in SUMMARY_METRICS)
    assert (k["shipments"], k["billable_kg"]) == (90.0, 900.0)
    assert hub_table(data, infeasible) == flow_table(data, infeasible) == linehaul_table(data, infeasible, 1.0) == []


def test_hub_vector_and_check_rows():
    assert hub_vector(None) == "" and hub_vector(pd.DataFrame(columns=["hub_id", "size"])) == ""
    assert hub_vector(pd.DataFrame({"hub_id": ["H_RJ", "H_BA"], "size": ["S", "L"]})) == "H_BA:L,H_RJ:S"
    assert check_table({"1_objective_equals_cost_parts": True, "5_binaries_integral": False}, "scenario", "S01@scaled") == [
        {"case_kind": "scenario", "case_id": "S01@scaled", "check_name": "1_objective_equals_cost_parts",
         "passed": True, "detail": None},
        {"case_kind": "scenario", "case_id": "S01@scaled", "check_name": "5_binaries_integral",
         "passed": False, "detail": None}]


@pytest.mark.parametrize("target, m, expected", [
    ("hub_fixed_cost", 0.5, 870.0),      # 920 - 50
    ("trip_cost", 2.0, 980.0),           # trips 1.2 x 100 = 120 instead of 60
    ("parcel_cost", 2.0, 980.0),         # first mile + handling 2 x 60 = 120 instead of 60
    ("parcel_freight", 1.5, 1255.0),     # both via H: 450 + 60 + 525 + 30 + 1.8 trips x 50 + 100
])
def test_scaled_levers_on_the_hand_solution(target, m, expected):
    data = fixture_h()
    scaled = data.scaled(target, m)
    assert solve_hub_network(scaled).objective == pytest.approx(expected)
    assert solve_hub_network(data).objective == pytest.approx(920.0)              # the original is unchanged


def test_scale_targets_match_the_config_and_bad_levers_are_refused():
    assert SCALE_TARGETS == MULTIPLIER_TARGETS
    with pytest.raises(ModelDataError, match="multiplier must be > 0"):
        fixture_h().scaled("trip_cost", 0)
    with pytest.raises(ModelDataError, match="unknown scale target"):
        fixture_h().scaled("diesel", 1.2)
