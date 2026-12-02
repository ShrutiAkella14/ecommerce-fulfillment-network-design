"""network_inputs: piece 1 derived costs (CN-38 / CN-39 hand values); piece 2 commodities."""
from dataclasses import FrozenInstanceError
from pathlib import Path

import pandas as pd
import pytest

from hubnet.network_inputs import (
    REGIONS, NetworkInputError, commodities, derived_costs, growth_by_region,
    reconcile_commodities, typed_values,
)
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


# ---- Piece 2: commodities and design-year volumes ----

FLOWS = pd.DataFrame({
    "flow_id": ["SP-010", "SP-690", "RJ-011"],
    "origin_state": ["SP", "SP", "RJ"],
    "dest_cep3": ["010", "690", "011"],
    "dest_state": ["SP", "AM", "SP"],
    "dest_region": ["SE", "N", "SE"],
    "shipments": [10, 4, 6],
    "actual_kg": [20.0, 10.0, 12.0],
    "billable_kg": [30.0, 16.0, 15.0],
    "freight_paid": [100.0, 80.0, 60.0],
})
GROWTH = {"N": 0.9, "NE": 1.0, "CO": 1.0, "SE": 1.1, "S": 1.0}


def test_design_volumes_by_hand():
    c = commodities(FLOWS, GROWTH, volume=2.0).set_index("flow_id")
    # SE: g 1.1 x V 2 = 2.2 ; N: 0.9 x 2 = 1.8
    assert c.loc["SP-010", ["n", "w", "actual_kg"]].tolist() == pytest.approx([22.0, 66.0, 44.0])
    assert c.loc["SP-690", ["n", "w", "actual_kg"]].tolist() == pytest.approx([7.2, 28.8, 18.0])
    assert c.loc["RJ-011", ["n", "w", "actual_kg"]].tolist() == pytest.approx([13.2, 33.0, 26.4])
    assert c.loc["SP-690", "base_freight_paid"] == 80.0      # observed money is never scaled


def test_reconciliation_gate_passes():
    for v in (1.0, 2.0, 37.5):
        checks = reconcile_commodities(commodities(FLOWS, GROWTH, v), FLOWS, GROWTH, v)
        assert all(checks.values()), checks


def test_reconciliation_catches_a_lost_commodity():
    comm = commodities(FLOWS, GROWTH).iloc[:2]
    checks = reconcile_commodities(comm, FLOWS, GROWTH)
    assert not checks["same_commodities"] and not checks["base_shipments"]


def test_identity_at_g1_v1():
    ones = {r: 1.0 for r in REGIONS}
    c = commodities(FLOWS, ones)
    assert c["n"].sum() == FLOWS["shipments"].sum()
    assert c["w"].sum() == pytest.approx(FLOWS["billable_kg"].sum())


def test_commodity_errors():
    with pytest.raises(NetworkInputError, match="no growth"):
        commodities(FLOWS, {"SE": 1.0})
    with pytest.raises(NetworkInputError, match="volume"):
        commodities(FLOWS, GROWTH, volume=0)
    with pytest.raises(NetworkInputError, match="repeat"):
        commodities(pd.concat([FLOWS, FLOWS.iloc[:1]]), GROWTH)
    with pytest.raises(NetworkInputError, match="lack columns"):
        commodities(FLOWS.drop(columns="billable_kg"), GROWTH)


def test_growth_by_region():
    summary = pd.DataFrame({
        "series": ["ALL", "N", "NE", "CO", "SE", "S"],
        "g_low": [0.93, 0.82, 0.94, 0.93, 0.92, 0.83],
        "g_central": [1.03, 0.97, 1.03, 1.04, 1.03, 0.98],
        "g_high": [1.13, 1.13, 1.12, 1.14, 1.14, 1.13],
    })
    assert growth_by_region(summary) == {"N": 0.97, "NE": 1.03, "CO": 1.04, "SE": 1.03, "S": 0.98}
    assert growth_by_region(summary, "high")["CO"] == 1.14
    with pytest.raises(NetworkInputError, match="no growth for regions: S"):
        growth_by_region(summary[summary["series"] != "S"])
    with pytest.raises(NetworkInputError, match="growth case"):
        growth_by_region(summary, "best")
