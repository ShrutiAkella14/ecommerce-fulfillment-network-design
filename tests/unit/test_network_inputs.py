"""Piece 1 of network_inputs: derived costs reproduce the CN-38 / CN-39 hand values."""
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from hubnet.network_inputs import NetworkInputError, derived_costs, typed_values
from hubnet.params import load_parameters

ROOT = Path(__file__).resolve().parents[2]
RENT = 20.36          # base-year national rent, BRL/m2/month (ref.v_warehouse_rent_base_year)
RATE = 1.25           # hand value: 1.25 x 2 axles x 120 km / 300 parcels = 1.00 BRL/parcel


@pytest.fixture(scope="module")
def values():
    return typed_values(load_parameters(ROOT))


@pytest.fixture(scope="module")
def costs(values):
    return derived_costs(values, RENT, RATE)


def test_truck_capacity_cn38(costs):
    assert costs.truck_payload_kg == pytest.approx(15_000)          # 90 m3 x 1e6 / 6000
    assert costs.kg_per_trip == pytest.approx(10_500)               # x 0.70


def test_labour_and_handling(costs):
    assert costs.loaded_cost_worker_month == pytest.approx(954 * 1.22 * 1.70)   # 1,978.596
    assert costs.loaded_cost_worker_day == pytest.approx(1978.596 / 22)
    assert costs.handling_per_parcel == pytest.approx(1978.596 / 22 / 300)      # 0.2998
    assert round(costs.handling_per_parcel, 2) == 0.30


def test_first_mile_per_parcel(costs):
    assert costs.first_mile_route_cost == pytest.approx(300.0)      # 1.25 x 2 x 120
    assert costs.first_mile_per_parcel == pytest.approx(1.00)       # / 300 parcels
    assert costs.parcel_cost == pytest.approx(1.00 + 1978.596 / 22 / 300)


def test_min_trips(costs):
    assert costs.min_trips_per_year == 156                          # 3 per week x 52


def test_hub_sizes(costs):
    s, l = costs.hub("S"), costs.hub("L")
    assert s.rent_cost + s.occupancy_cost == pytest.approx(1_465_920)           # ~R$ 1.47M/yr
    assert s.staff_cost == pytest.approx(6 * 1978.596 * 12)
    assert s.fixed_cost == pytest.approx(1_608_378.912)
    assert l.fixed_cost == pytest.approx(15_000 * RENT * 12 * 1.2 + 12 * 1978.596 * 12)
    assert (s.capacity_parcels, l.capacity_parcels) == (3_000_000, 9_000_000)


def test_low_high_values_are_used(values):
    lo = derived_costs(typed_values(load_parameters(ROOT), "low"), RENT, RATE)
    assert lo.load_factor == 0.50 and lo.min_trips_per_year == 52
    assert lo.handling_per_parcel > derived_costs(values, RENT, RATE).handling_per_parcel


def test_bad_inputs_raise(values):
    with pytest.raises(NetworkInputError, match="missing"):
        derived_costs({k: x for k, x in values.items() if k != "hub.area_m2_s"}, RENT, RATE)
    with pytest.raises(NetworkInputError, match="load_factor"):
        derived_costs({**values, "linehaul.load_factor": 0.0}, RENT, RATE)
    with pytest.raises(NetworkInputError, match="<= 1"):
        derived_costs({**values, "linehaul.load_factor": 1.2}, RENT, RATE)
    with pytest.raises(NetworkInputError, match="rent"):
        derived_costs(values, 0.0, RATE)
    with pytest.raises(NetworkInputError, match="unknown hub size"):
        derived_costs(values, RENT, RATE).hub("M")


def test_frozen(costs):
    with pytest.raises(FrozenInstanceError):
        costs.load_factor = 0.9
