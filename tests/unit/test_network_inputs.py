"""network_inputs: piece 1 derived costs (CN-38 / CN-39 hand values); 2 commodities; 3 pruning;
4 linehaul trip cost (D6 worked example)."""
from dataclasses import FrozenInstanceError
from pathlib import Path

import pandas as pd
import pytest

from hubnet.network_inputs import (
    REGIONS, NetworkInputError, allowed_routes, candidate_hubs, commodities, derived_costs,
    firstmile_rate, growth_by_region, lane_costs, reconcile_commodities, route_summary,
    tariff_rate, trip_cost, typed_values,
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


# ---- Piece 3: candidate hubs and route pruning ----

CANDIDATES = pd.DataFrame({
    "hub_id": ["H1", "H2", "H3"],
    "state": ["PE", "BA", "SP"],
    "state_kg_share": [0.10, 0.004, 0.02],
})
COMM = pd.DataFrame({"flow_id": ["k1", "k2"], "origin_state": ["SP", "SP"],
                     "dest_cep3": ["500", "130"], "n": [10.0, 30.0], "w": [40.0, 60.0]})
D_OH = pd.DataFrame({"origin_state": ["SP"] * 3, "hub_id": ["H1", "H2", "H3"], "gc_km": [800.0, 500.0, 200.0]})
D_HD = pd.DataFrame({"hub_id": ["H1", "H1", "H2", "H2", "H3", "H3"],
                     "cep3": ["500", "130", "500", "130", "500", "130"],
                     "gc_km": [250.0, 750.0, 550.0, 450.0, 900.0, 120.0]})
D_OD = pd.DataFrame({"origin_state": ["SP", "SP"], "cep3": ["500", "130"], "gc_km": [1000.0, 100.0]})


def _routes(threshold=0.005, l_max=600.0, rho=1.3):
    hubs = candidate_hubs(CANDIDATES, threshold)
    return allowed_routes(COMM, hubs, D_OH, D_HD, D_OD, l_max, rho)


def test_candidate_threshold():
    assert candidate_hubs(CANDIDATES, 0.005)["hub_id"].tolist() == ["H1", "H3"]
    assert candidate_hubs(CANDIDATES, 0.0)["hub_id"].tolist() == ["H1", "H2", "H3"]
    with pytest.raises(NetworkInputError, match="no candidate"):
        candidate_hubs(CANDIDATES, 0.5)
    with pytest.raises(NetworkInputError, match="threshold"):
        candidate_hubs(CANDIDATES, 1.0)


def test_pruning_by_hand():
    r = _routes()
    # k1 via H1: 250 <= 600 and 800 + 250 = 1050 <= 1.3 x 1000. H3 fails L_max (900);
    # k2 via H3: 200 + 120 = 320 > 1.3 x 100 = 130 (detour); k2 via H1 fails both.
    assert list(zip(r["flow_id"], r["hub_id"])) == [("k1", "H1")]
    assert r.loc[0, ["km_oh", "km_hd", "km_od"]].tolist() == [800.0, 250.0, 1000.0]


def test_threshold_zero_adds_small_state_hub():
    assert list(zip(_routes(0.0)["flow_id"], _routes(0.0)["hub_id"])) == [("k1", "H1"), ("k1", "H2")]


def test_pruning_check_settings_and_boundaries():
    # 900 <= 900 and 200 + 900 = 1100 <= 1.6 x 1000: limits are inclusive
    assert list(zip(*[_routes(l_max=900.0, rho=1.6)[c] for c in ("flow_id", "hub_id")])) == [("k1", "H1"), ("k1", "H3")]
    assert _routes(l_max=249.0).empty


def test_route_summary():
    s = route_summary(COMM, _routes())
    assert s["commodities_with_hub_option"] == 1 and s["routes"] == 1
    assert s["share_of_shipments_with_option"] == pytest.approx(10 / 40)
    assert s["share_of_billable_kg_with_option"] == pytest.approx(40 / 100)


def test_missing_distance_is_an_error():
    with pytest.raises(NetworkInputError, match="missing km_hd"):
        allowed_routes(COMM, candidate_hubs(CANDIDATES, 0.005), D_OH, D_HD.iloc[1:], D_OD, 600.0, 1.3)
    with pytest.raises(NetworkInputError, match="rho"):
        _routes(rho=0.9)


# ---- Piece 4: linehaul trip cost and first-mile rate ----

# ANTT Res. 5.820/2018 general cargo, BRL/km/axle (official act), 30 bands of 100 km,
# converted to base-year reais with one factor (Jun 2018 -> base year), as in ref.
ANTT_2018 = [2.10, 1.28, 1.11, 1.04, 1.00, 0.98, 0.96, 0.95, 0.94, 0.93,
             0.92, 0.92, 0.91, 0.91, 0.91, 0.90, 0.90, 0.90, 0.90, 0.89,
             0.89, 0.89, 0.89, 0.89, 0.89, 0.89, 0.89, 0.89, 0.88, 0.88]
TO_BASE = 0.97935490947825271024
BANDS = pd.DataFrame({"km_from": [100 * i + 1 for i in range(30)],
                      "km_to": [100 * (i + 1) for i in range(30)],
                      "rate_base_year": [r * TO_BASE for r in ANTT_2018]})


def test_tariff_bands_and_boundaries():
    assert tariff_rate(BANDS, 100.0) == pytest.approx(2.10 * TO_BASE)     # 1-100
    assert tariff_rate(BANDS, 100.2) == pytest.approx(1.28 * TO_BASE)     # ceil 101 -> 101-200
    assert tariff_rate(BANDS, 3000.0) == pytest.approx(0.88 * TO_BASE)
    assert tariff_rate(BANDS, 6600.0) == pytest.approx(0.88 * TO_BASE)    # last_band rule
    assert list(tariff_rate(BANDS, [50.0, 450.0])) == pytest.approx([2.10 * TO_BASE, 1.00 * TO_BASE])


def test_phase4_worked_example():
    # 5 axles, 500 road km (test_ref_layer): loaded 2,448.39 ; empty return 4,554.00
    assert round(trip_cost(BANDS, 500.0, 5, 0.0), 2) == 2448.39
    assert round(trip_cost(BANDS, 500.0, 5, 1.0), 2) == 4554.00
    mixed = 0.62 * trip_cost(BANDS, 500.0, 5, 0.0) + 0.38 * trip_cost(BANDS, 500.0, 5, 1.0)
    assert trip_cost(BANDS, 500.0, 5, 0.38) == pytest.approx(mixed)
    assert trip_cost(BANDS, 0.0, 5, 1.0) == 0.0


def test_first_mile_with_the_real_rate(values):
    rate = firstmile_rate(BANDS, values)                                   # 120 km -> 101-200
    assert rate == pytest.approx(1.28 * TO_BASE)                           # 1.2536
    costs = derived_costs(values, RENT, rate)
    assert costs.first_mile_per_parcel == pytest.approx(1.28 * TO_BASE * 2 * 120 / 300)   # 1.0029


def test_lane_costs_by_hand(values):
    d_oh = pd.DataFrame({"origin_state": ["SP", "SP", "RJ"], "hub_id": ["H1", "H9", "H1"],
                         "gc_km": [400.0, 10.0, 0.0]})
    lanes = lane_costs(d_oh, pd.DataFrame({"hub_id": ["H1"]}), BANDS, values)
    assert lanes["hub_id"].tolist() == ["H1", "H1"]                        # H9 is not a candidate
    sp = lanes[lanes["origin_state"] == "SP"].iloc[0]
    assert sp["road_km"] == pytest.approx(492.0)                           # 400 x 1.23
    assert sp["trip_cost"] == pytest.approx(2 * 492.0 * 0.93 * TO_BASE * 5)   # 984 km -> 901-1000
    assert lanes[lanes["origin_state"] == "RJ"].iloc[0]["trip_cost"] == 0.0


def test_tariff_errors(values):
    with pytest.raises(NetworkInputError, match="contiguous"):
        tariff_rate(BANDS.drop(index=3), 50.0)
    with pytest.raises(NetworkInputError, match="start at 1"):
        tariff_rate(BANDS.iloc[1:], 150.0)
    with pytest.raises(NetworkInputError, match="beyond"):
        tariff_rate(BANDS, 50.0, beyond="extrapolate")
    with pytest.raises(NetworkInputError, match="empty_return_share"):
        trip_cost(BANDS, 100.0, 5, 1.5)
    with pytest.raises(NetworkInputError, match="no lanes"):
        lane_costs(pd.DataFrame({"origin_state": ["SP"], "hub_id": ["H1"], "gc_km": [1.0]}),
                   pd.DataFrame({"hub_id": ["H2"]}), BANDS, values)
