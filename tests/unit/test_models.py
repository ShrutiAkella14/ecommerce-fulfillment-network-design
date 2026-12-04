"""M0 / M1 / M2 on Fixture H: the hand-derived answers of docs/model_formulation.md Sec. 10."""
import dataclasses

import pandas as pd
import pytest

from hubnet.optimize.models import ModelData, ModelDataError, evaluate_status_quo, solve_hub_network
from hubnet.optimize.results import ResultError, SolveResult


def fixture_h(capacity=100.0):
    """One origin O, one hub H (fixed 100, capacity 100 parcels = 1,000 kg at 10 kg/parcel, CN-76)."""
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [capacity]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))


def _share(result, flow_id, route):
    f = result.flows
    return float(f.loc[(f["flow_id"] == flow_id) & (f["route"] == route), "share"].iloc[0])


def _trips(result):
    return float(result.lanes["trips"].iloc[0])


def test_m0():
    m0 = evaluate_status_quo(fixture_h())
    assert m0.is_optimal and m0.objective == 1300.0
    assert m0.service[7] == pytest.approx((60 * 0.5 + 30 * 0.8) / 90)          # 0.600


def test_m1_opens_hub():
    m1 = solve_hub_network(fixture_h())
    assert m1.is_optimal and m1.objective == pytest.approx(920.0)
    assert m1.hubs.to_dict("records") == [{"hub_id": "H", "size": "S"}]
    assert _share(m1, "k1", "H") == pytest.approx(1.0) and _share(m1, "k2", "direct") == pytest.approx(1.0)
    assert _trips(m1) == pytest.approx(1.2)
    assert m1.costs == pytest.approx({"direct": 400.0, "last_leg": 300.0, "first_mile_handling": 60.0,
                                      "linehaul": 60.0, "fixed": 100.0})
    assert m1.service[7] == pytest.approx((60 * 0.9 + 30 * 0.8) / 90)          # 0.867


def test_forced_closure():
    closed = solve_hub_network(fixture_h(), forced_closed=("H",))
    assert closed.is_optimal and closed.objective == pytest.approx(1300.0) and closed.hubs.empty


def test_adoption_half():
    half = solve_hub_network(fixture_h(), adoption=0.5)
    assert half.objective == pytest.approx(1170.0)
    assert _share(half, "k1", "H") == pytest.approx(0.5) and _share(half, "k2", "H") == pytest.approx(0.5)
    assert _trips(half) == pytest.approx(1.0)                                  # 450 kg: the minimum trip


def test_m2_service():
    m2 = solve_hub_network(fixture_h(), service_floor=(7, 0.90))
    assert m2.model == "M2" and m2.is_optimal and m2.objective == pytest.approx(926.6667, abs=1e-3)
    assert _share(m2, "k2", "H") == pytest.approx(2 / 3) and _trips(m2) == pytest.approx(1.6)
    assert m2.service[7] == pytest.approx(0.90)


def test_m2_infeasible():
    m2 = solve_hub_network(fixture_h(), service_floor=(7, 0.96))
    assert m2.status == "Infeasible" and m2.objective is None and m2.costs == {} and m2.flows is None


def test_capacity_binds_in_parcels():
    # CN-76: capacity 50 parcels < k1's 60 -> 5/6 of k1 via H: 360 x 5/6 + 900 / 6 + 50 + 100 + 400 = 1,000
    tight = solve_hub_network(fixture_h(capacity=50.0))
    assert tight.objective == pytest.approx(1000.0) and _share(tight, "k1", "H") == pytest.approx(5 / 6)


def test_results_refuse_cost_without_a_solution():
    with pytest.raises(ResultError, match="no cost"):
        SolveResult(model="M1", status="Infeasible", objective=5.0)
    with pytest.raises(ResultError, match="every cost part"):
        SolveResult(model="M1", status="Optimal", objective=5.0, costs={"direct": 5.0})
    with pytest.raises(ResultError, match="status"):
        SolveResult(model="M1", status="OK")


def test_model_data_errors():
    h = fixture_h()
    with pytest.raises(ModelDataError, match="unknown hub"):
        dataclasses.replace(h, routes=h.routes.assign(hub_id=["H", "X"]))
    with pytest.raises(ModelDataError, match="lane"):
        dataclasses.replace(h, lanes=h.lanes.assign(hub_id="X"))
    with pytest.raises(ModelDataError, match="adoption"):
        solve_hub_network(h, adoption=1.5)
    with pytest.raises(ModelDataError, match="D = 5"):
        solve_hub_network(h, service_floor=(5, 0.5))


def test_fixed_design_holds_every_hub_decision():
    # spec Sec. 12 forced scenarios: listed (hub, size) pairs open, every other hub closed, flows re-optimised
    held = solve_hub_network(fixture_h(), fixed_design=(("H", "S"),))
    assert held.is_optimal and held.objective == pytest.approx(920.0)
    assert held.settings["fixed_design"] == (("H", "S"),)
    shut = solve_hub_network(fixture_h(), fixed_design=())
    assert shut.objective == pytest.approx(1300.0) and shut.hubs.empty


def test_fixed_design_pays_for_a_hub_the_optimum_would_not_open():
    # fixed cost 1,000: M1 stays direct (1,300); held open, k1 still uses it: 400 + 300 + 60 + 60 + 1,000 = 1,820
    hubs = pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [1000.0], "capacity_parcels": [100.0]})
    data = dataclasses.replace(fixture_h(), hubs=hubs)
    assert solve_hub_network(data).objective == pytest.approx(1300.0)
    held = solve_hub_network(data, fixed_design=(("H", "S"),))
    assert held.objective == pytest.approx(1820.0) and _share(held, "k1", "H") == pytest.approx(1.0)
    assert _share(held, "k2", "direct") == pytest.approx(1.0)


def test_fixed_design_errors():
    with pytest.raises(ModelDataError, match="unknown hub sizes"):
        solve_hub_network(fixture_h(), fixed_design=(("H", "L"),))
    with pytest.raises(ModelDataError, match="forced closed and fixed open"):
        solve_hub_network(fixture_h(), forced_closed=("H",), fixed_design=(("H", "S"),))
    two = pd.DataFrame({"hub_id": ["H", "H"], "size": ["S", "L"], "fixed_cost": [100.0, 200.0],
                        "capacity_parcels": [100.0, 300.0]})
    with pytest.raises(ModelDataError, match="two sizes"):
        solve_hub_network(dataclasses.replace(fixture_h(), hubs=two), fixed_design=(("H", "S"), ("H", "L")))
