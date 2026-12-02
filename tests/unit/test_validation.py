"""ModelData.from_network_inputs and the Sec. 13 robustness rule."""
import dataclasses
from types import SimpleNamespace

import pandas as pd
import pytest

from hubnet.optimize.models import ModelData, solve_hub_network
from hubnet.optimize.validation import compare_solves


def _fixture_ni():
    """A NetworkInputs-shaped object holding Fixture H (two hub sizes, as in the real inputs)."""
    costs = SimpleNamespace(parcel_cost=1.0, kg_per_trip=500.0, min_trips_per_year=1.0,
                            hubs=(SimpleNamespace(size="S", fixed_cost=100.0, capacity_parcels=100.0),
                                  SimpleNamespace(size="L", fixed_cost=250.0, capacity_parcels=300.0)))
    return SimpleNamespace(
        commodities=pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["O", "O"], "n": [60.0, 30.0],
                                  "w": [600.0, 300.0], "c_dir": [900.0, 400.0], "p_7": [0.5, 0.8], "g": [1.0, 1.0]}),
        routes=pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H", "H"], "c_last": [300.0, 350.0],
                             "p_7": [0.9, 0.95], "km_hd": [10.0, 20.0]}),
        lanes=pd.DataFrame({"origin_state": ["O"], "hub_id": ["H"], "trip_cost": [50.0], "road_km": [100.0]}),
        hubs=pd.DataFrame({"hub_id": ["H"], "state": ["XX"]}), costs=costs, settings={"d_values": (7,)})


def test_from_network_inputs_builds_fixture_h():
    data = ModelData.from_network_inputs(_fixture_ni())
    assert list(data.hubs["size"]) == ["S", "L"] and data.parcel_cost == 1.0 and data.min_trips == 1.0
    m1 = solve_hub_network(data)
    assert m1.objective == pytest.approx(920.0)                    # the small size is chosen
    assert m1.hubs.to_dict("records") == [{"hub_id": "H", "size": "S"}]


def test_compare_solves_rule():
    data = ModelData.from_network_inputs(_fixture_ni())
    base = solve_hub_network(data)
    assert compare_solves("same", base, solve_hub_network(data)).passed
    closed = solve_hub_network(data, forced_closed=("H",))
    check = compare_solves("different hubs", base, closed)
    assert not check.passed and check.alt_hubs == () and check.cost_change == pytest.approx(380 / 920)
    near = dataclasses.replace(base, objective=base.objective * 1.004)
    assert compare_solves("within 0.5%", base, near).passed
    far = dataclasses.replace(base, objective=base.objective * 1.006)
    assert not compare_solves("beyond 0.5%", base, far).passed
    infeasible = solve_hub_network(data, service_floor=(7, 0.96))
    assert not compare_solves("no solution", base, infeasible).passed
