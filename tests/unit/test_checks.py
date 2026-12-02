"""check_solution: good solves pass every identity; corrupted results are caught."""
import dataclasses

import pandas as pd
import pytest

from hubnet.optimize.checks import SolutionCheckError, check_m0_identity, check_solution, solution_checks
from hubnet.optimize.models import ModelData, evaluate_status_quo, solve_hub_network


def fixture_h():
    """Fixture H, as in test_models.py (docs/model_formulation.md Sec. 2)."""
    return ModelData(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.50, 0.80]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.90, 0.95]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "size": ["S"], "fixed_cost": [100.0], "capacity_parcels": [100.0]}),
        parcel_cost=1.0, kg_per_trip=500.0, min_trips=1.0, d_values=(7,))


@pytest.mark.parametrize("kwargs", [{}, {"adoption": 0.5}, {"service_floor": (7, 0.90)}, {"forced_closed": ("H",)}])
def test_good_solves_pass_every_identity(kwargs):
    result = solve_hub_network(fixture_h(), **kwargs)
    checks = check_solution(fixture_h(), result)
    assert all(checks.values()) and ("6_service_floor" in checks) == ("service_floor" in kwargs)


def test_m0_passes():
    assert all(check_solution(fixture_h(), evaluate_status_quo(fixture_h())).values())


def test_m0_identity():
    assert check_m0_identity(fixture_h())


def _corrupt(result, **changes):
    return dataclasses.replace(result, **changes)


def test_corrupted_results_are_caught():
    data, good = fixture_h(), solve_hub_network(fixture_h())
    cases = {
        "1_objective_equals_cost_parts": _corrupt(good, objective=good.objective - 50),
        "4_trips_carry_the_kg": _corrupt(good, lanes=good.lanes.assign(trips=1.0)),          # 600 kg needs 1.2
        "3_no_flow_via_closed_hub": _corrupt(good, hubs=good.hubs.iloc[0:0]),
        "2_shares_sum_to_one": _corrupt(good, flows=good.flows.assign(share=good.flows["share"] * 0.9)),
    }
    for name, bad in cases.items():
        assert not solution_checks(data, bad)[name], name
        with pytest.raises(SolutionCheckError, match=name):
            check_solution(data, bad)


def test_infeasible_has_nothing_to_check():
    with pytest.raises(SolutionCheckError, match="no solution"):
        check_solution(fixture_h(), solve_hub_network(fixture_h(), service_floor=(7, 0.96)))
