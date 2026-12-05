"""network_inputs: piece 1 derived costs (CN-38 / CN-39 hand values); 2 commodities; 3 pruning;
4 linehaul trip cost (D6 worked example); 5 parcel costs (run 116 coefficients);
6 P(lead time <= D) (run 117 coefficients); 7 end-to-end build_inputs; 8 storage rows."""
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from hubnet import freight_model as fm
from hubnet import transit_model as tm
from hubnet.network_inputs import (
    INPUT_QUERIES, REGIONS, NetworkInputError, allowed_routes, build_inputs, candidate_hubs, commodities,
    derived_costs, design_shift_at, read_inputs,
    direct_costs, direct_service, firstmile_rate, freight_coefs, growth_by_region, hub_service,
    hub_tau_days, lane_costs, last_leg_costs, price_legs, pricing_parcels, prob_within,
    reconcile_commodities, route_summary, service_parcels, storage_rows, tariff_rate, transit_coefs, transit_mu,
    trip_cost, typed_values,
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


# ---- Piece 5: direct and last-leg parcel costs (freight run coefficients) ----

RUN116 = {  # model.freight_fit_coef, run 116
    "C(dest_region)[T.NE]": 0.07557946828305054, "C(dest_region)[T.N]": 0.09990059782552017,
    "C(dest_region)[T.SE]": -0.039027623685196015, "C(dest_region)[T.S]": 0.002684273544808606,
    "C(month)[T.2018-06]": 0.09888522721557044, "C(month)[T.2018-07]": 0.10586875579785197,
    "C(origin_region)[T.NE]": -0.07315379377785698, "C(origin_region)[T.SE]": -0.11981582563469848,
    "C(origin_region)[T.S]": -0.019595515281434567, "Intercept": 2.671860528666067,
    "ln_items": 0.7289539192092103, "ln_kg": 0.21685681287829442, "ln_km": 0.041426053845167066,
    "ln_km_over_100": 0.20177834820724955, "ln_km_over_1000": 0.4209986625768913,
    "ln_km_over_300": -0.1652450444389952, "same_state": -0.27194940969466047}
FIT116 = {"weight_col": "actual_kg", "distance_knots_km": [100, 300, 1000], "distance_floor_km": 5.0,
          "design_level_factor": 1.159869}
RANGE116 = pd.DataFrame({"same_state": [False, True], "min_km": [5.0, 5.0], "max_km": [3398.553, 927.395]})


def _coefs116():
    return freight_coefs(FIT116, pd.DataFrame({"term": list(RUN116), "estimate": list(RUN116.values())}), RANGE116)


def _leg(**kw):
    base = {"actual_kg": 2.0, "km": 500.0, "same_state": False, "origin_region": "SE",
            "dest_region": "NE", "n_items": 1}
    return pd.DataFrame([{**base, **kw}])


def test_one_parcel_by_hand_run116():
    # 2 kg, 1 item, 500 km, SE seller -> NE customer, other state:
    # 2.67186 + 0.21686 ln2 + 0.04143 ln500 + 0.20178 ln5 - 0.16525 ln(5/3) - 0.11982 + 0.07558
    import math
    log = (2.671860528666067 + 0.21685681287829442 * math.log(2) + 0.041426053845167066 * math.log(500)
           + 0.20177834820724955 * math.log(5) - 0.1652450444389952 * math.log(5 / 3)
           - 0.11981582563469848 + 0.07557946828305054)
    priced = price_legs(_coefs116(), _leg())
    assert priced.loc[0, "price"] == pytest.approx(math.exp(log) * 1.159869)
    assert round(priced.loc[0, "price"], 2) == 30.69
    assert not priced.loc[0, "unseen_region"] and not priced.loc[0, "out_of_range"]


def test_matches_statsmodels_prediction():
    rng = np.random.default_rng(7)
    n = 600
    raw = pd.DataFrame({
        "purchase_date": pd.to_datetime("2018-05-01") + pd.to_timedelta(rng.integers(0, 92, n), unit="D"),
        "origin_state": "SP", "dest_state": "XX",
        "origin_region": rng.choice(["CO", "NE", "SE", "S"], n), "dest_region": rng.choice(["CO", "N", "NE", "SE", "S"], n),
        "same_state": rng.random(n) < 0.3, "n_items": rng.integers(1, 4, n),
        "actual_kg": rng.uniform(0.2, 20, n), "billable_kg": rng.uniform(0.2, 25, n),
        "distance_km": rng.uniform(1, 3000, n)})
    raw["freight_paid"] = np.exp(2 + 0.3 * np.log(raw["actual_kg"]) + 0.2 * np.log(raw["distance_km"].clip(5))
                                 + rng.normal(0, 0.2, n))
    frame = fm.prepare(raw, fm.FreightSpec(weight_col="actual_kg")).frame
    fit = fm.fit_fm1(frame)
    level = fm.level_factor(frame["freight_paid"], fm.predict_fm1_shape(fit, frame))
    stored = pd.DataFrame({"term": fit.result.params.index, "estimate": fit.result.params.to_numpy()})
    c = freight_coefs({"weight_col": "actual_kg", "distance_knots_km": list(fit.knots_km),
                       "distance_floor_km": 5.0, "design_level_factor": level}, stored, RANGE116)
    legs = frame.rename(columns={"distance_km": "km"})[["actual_kg", "km", "same_state", "origin_region", "dest_region", "n_items"]]
    ours = price_legs(c, legs)["price"].to_numpy()
    theirs = (fm.predict_fm1_shape(fit, frame) * level).to_numpy()
    assert np.allclose(ours, theirs, rtol=1e-9, atol=0)


def test_unseen_north_origin_uses_reference_and_is_flagged():
    c = _coefs116()
    north, co = price_legs(c, _leg(origin_region="N")), price_legs(c, _leg(origin_region="CO"))
    assert north.loc[0, "price"] == pytest.approx(co.loc[0, "price"])
    assert north.loc[0, "unseen_region"] and not co.loc[0, "unseen_region"]


def test_range_guard_by_same_state():
    c = _coefs116()
    assert price_legs(c, _leg(km=927.0, same_state=True)).loc[0, "out_of_range"] == False
    assert price_legs(c, _leg(km=928.0, same_state=True)).loc[0, "out_of_range"] == True
    assert price_legs(c, _leg(km=3398.0)).loc[0, "out_of_range"] == False
    assert price_legs(c, _leg(km=1.0)).loc[0, "model_km"] == 5.0          # 5 km floor


P_COMM = pd.DataFrame({"flow_id": ["SP_010", "SP_410"], "origin_state": ["SP", "SP"],
                       "dest_cep3": ["010", "410"], "dest_state": ["SP", "BA"], "dest_region": ["SE", "NE"],
                       "base_shipments": [2.0, 1.0], "base_actual_kg": [5.0, 4.85],
                       "n": [4.4, 1.1], "g": [1.1, 1.1]})
P_PARCELS = pd.DataFrame({"origin_state": ["SP", "SP", "SP"], "dest_cep3": ["010", "010", "010"],
                          "dest_state": ["SP"] * 3, "origin_region": ["SE"] * 3, "dest_region": ["SE"] * 3,
                          "n_items": [1, 2, 1], "actual_kg": [2.0, 3.0, None], "distance_km": [12.0, 30.0, 20.0]})
P_DIST = pd.DataFrame({"origin_state": ["SP", "SP"], "cep3": ["010", "410"], "gc_km": [10.0, 1450.0]})


def test_pricing_parcels_and_fallback():
    pp = pricing_parcels(P_PARCELS, P_COMM, P_DIST, {"SP": "SE"})
    assert len(pp) == 3 and pp["fallback"].sum() == 1                       # the kg-less parcel is not priced
    fb = pp[pp["fallback"]].iloc[0]
    assert (fb["flow_id"], fb["actual_kg"], fb["distance_km"], fb["n_items"], fb["parcels"]) == ("SP_410", 4.85, 1450.0, 1, 1.0)
    assert bool(pp.loc[pp["flow_id"] == "SP_010", "same_state"].all())


def test_direct_costs_scale_and_flags():
    c = _coefs116()
    pp = pricing_parcels(P_PARCELS, P_COMM, P_DIST, {"SP": "SE"})
    d = direct_costs(c, pp, P_COMM).set_index("flow_id")
    by_hand = price_legs(c, pp.rename(columns={"distance_km": "km"}))
    sp010 = by_hand.loc[by_hand["flow_id"] == "SP_010", "price"].sum()
    assert d.loc["SP_010", "c_dir"] == pytest.approx(sp010 * 4.4 / 2.0)    # x g x V
    assert d.loc["SP_410", "fallback"] and not d.loc["SP_010", "fallback"]


def test_last_leg_from_the_hub():
    c = _coefs116()
    pp = pricing_parcels(P_PARCELS, P_COMM, P_DIST, {"SP": "SE"})
    hubs = pd.DataFrame({"hub_id": ["H_BA", "H_AM"], "state": ["BA", "AM"], "region_code": ["NE", "N"]})
    routes = pd.DataFrame({"flow_id": ["SP_410", "SP_410", "SP_010"], "hub_id": ["H_BA", "H_AM", "H_BA"],
                           "km_hd": [40.0, 2500.0, 1400.0]})
    last = last_leg_costs(c, pp, P_COMM, routes, hubs).set_index(["flow_id", "hub_id"])
    leg = price_legs(c, _leg(actual_kg=4.85, km=40.0, same_state=True, origin_region="NE", dest_region="NE"))
    assert last.loc[("SP_410", "H_BA"), "c_last"] == pytest.approx(leg.loc[0, "price"] * 1.1)
    assert last.loc[("SP_410", "H_BA"), "same_state"] and not last.loc[("SP_410", "H_BA"), "out_of_range"]
    assert last.loc[("SP_410", "H_AM"), "unseen_region"]                     # North hub origin
    assert last.loc[("SP_010", "H_BA"), "out_of_range"] == False and len(last) == 3


def test_freight_coef_errors():
    stored = pd.DataFrame({"term": list(RUN116), "estimate": list(RUN116.values())})
    with pytest.raises(NetworkInputError, match="actual_kg"):
        freight_coefs({**FIT116, "weight_col": "billable_kg"}, stored, RANGE116)
    with pytest.raises(NetworkInputError, match="ln_km_over_300"):
        freight_coefs(FIT116, stored[stored["term"] != "ln_km_over_300"], RANGE116)
    with pytest.raises(NetworkInputError, match="differ"):
        pricing_parcels(P_PARCELS.iloc[:1], P_COMM, P_DIST, {"SP": "SE"})


# ---- Piece 6: P(lead time <= D) for direct and hub routes ----

RUN117 = {  # model.transit_fit_coef, run 117
    "C(dest_region)[T.NE]": 0.23687656108596306, "C(dest_region)[T.N]": 0.3111302393361925,
    "C(dest_region)[T.SE]": -0.045110577672371734, "C(dest_region)[T.S]": 0.047274802266624026,
    "C(month)[T.2018-06]": -0.23450214888065113, "C(month)[T.2018-07]": -0.31996806151730683,
    "C(origin_region)[T.NE]": 0.13225235233870922, "C(origin_region)[T.SE]": 0.08749606866837717,
    "C(origin_region)[T.S]": 0.005867361587584068, "Intercept": 0.28656186314282095,
    "ln_km": 0.28359753376281893, "same_state": -0.3513650163066491}
FIT117 = {"distance_floor_km": 5.0, "min_transit_days": 0.25, "design_shift": -0.40543397415396254, "n_resid": 5}
TOY_RESID = [-0.5, -0.2, 0.0, 0.3, 0.9]


def _t117(resid=TOY_RESID, **kw):
    return transit_coefs({**FIT117, **kw, "n_resid": len(resid)},
                         pd.DataFrame({"term": list(RUN117), "estimate": list(RUN117.values())}), RANGE116, resid)


def test_design_shift_is_one_trend_step_from_july():
    # Jul + 1.0 x (Jul - Jun), relative to the May base month (run 117)
    jul, jun = RUN117["C(month)[T.2018-07]"], RUN117["C(month)[T.2018-06]"]
    assert jul + 1.0 * (jul - jun) == pytest.approx(FIT117["design_shift"])


def test_direct_probability_by_hand_run117():
    import math
    c = _t117()
    leg = transit_mu(c, pd.DataFrame([{"km": 500.0, "same_state": False, "origin_region": "SE", "dest_region": "NE"}]))
    mu = 0.28656186314282095 + 0.28359753376281893 * math.log(500) + 0.08749606866837717 + 0.23687656108596306 - 0.40543397415396254
    assert leg.loc[0, "mu"] == pytest.approx(mu)                         # 1.9679: e^mu = 7.16 days at the residual 0
    # handoff 2 days, D = 10: room 8, x = ln 8 - mu = 0.1115 -> residuals <= x: 3 of 5
    assert prob_within(c, [mu], [10 - 2.0])[0] == pytest.approx(3 / 5)
    assert prob_within(c, [mu], [7 - 7.5])[0] == 0.0                     # handoff alone exceeds D


def test_matches_transit_model_functions():
    rng = np.random.default_rng(11)
    n = 500
    raw = pd.DataFrame({
        "purchase_date": pd.to_datetime("2018-05-01") + pd.to_timedelta(rng.integers(0, 92, n), unit="D"),
        "origin_state": "SP", "dest_state": "XX", "origin_region": rng.choice(["CO", "NE", "SE", "S"], n),
        "dest_region": rng.choice(["CO", "N", "NE", "SE", "S"], n), "same_state": rng.random(n) < 0.3,
        "distance_km": rng.uniform(1, 3000, n), "handoff_days": rng.uniform(0, 6, n)})
    raw["transit_days"] = np.exp(0.5 + 0.3 * np.log(raw["distance_km"].clip(5)) + rng.normal(0, 0.5, n))
    frame = tm.prepare_transit(raw)
    fit = tm.with_month_residuals(tm.fit_tm1(frame), frame, "2018-07")
    shift = tm.carried_shift(fit, "2018-07", "2018-06")
    stored = pd.DataFrame({"term": fit.result.params.index, "estimate": fit.result.params.to_numpy()})
    c = transit_coefs({"distance_floor_km": 5.0, "min_transit_days": 0.25, "design_shift": shift},
                      stored, RANGE116, fit.resid)
    legs = transit_mu(c, frame.rename(columns={"distance_km": "km"})[["km", "same_state", "origin_region", "dest_region"]])
    theirs_mu = tm.shape_log(fit, frame) + shift
    assert np.allclose(legs["mu"].to_numpy(), theirs_mu.to_numpy(), rtol=0, atol=1e-12)
    for d in (5, 10, 21):
        ours = prob_within(c, legs["mu"], d - frame["handoff_days"].to_numpy())
        theirs = tm.prob_total_within(fit, theirs_mu, frame["handoff_days"], d)
        assert np.array_equal(ours, theirs.to_numpy())


def test_hub_tau(values):
    # 3 departures/week -> wait 7/6 d ; 1300 road km / (65 x 10) = 2 d ; dwell 12 h = 0.5 d
    assert hub_tau_days(values, 1300.0) == pytest.approx(7 / 6 + 2.0 + 0.5)


S_PP = pd.DataFrame({
    "flow_id": ["k1", "k1", "k1", "k2"], "origin_state": ["SP"] * 4, "dest_state": ["BA"] * 4,
    "dest_region": ["NE"] * 4, "origin_region": ["SE"] * 4, "distance_km": [1450.0] * 4, "same_state": [False] * 4,
    "handoff_days": [1.0, 3.0, None, None], "parcels": [1.0, 1.0, 1.0, 2.0]})


def test_service_parcels_cn74():
    sp = service_parcels(S_PP)
    assert len(sp) == 3                                                  # k1's parcel without handoff is left out
    k2 = sp[sp["flow_id"] == "k2"].iloc[0]
    assert k2["handoff_days"] == 2.0 and k2["handoff_imputed"]           # SP median of 1.0 and 3.0
    assert not sp.loc[sp["flow_id"] == "k1", "handoff_imputed"].any()


def test_direct_and_hub_service(values):
    c = _t117()
    sp = service_parcels(S_PP)
    direct = direct_service(c, sp, (10,)).set_index("flow_id")
    legs = transit_mu(c, sp.rename(columns={"distance_km": "km"}))
    p = prob_within(c, legs["mu"], 10 - sp["handoff_days"].to_numpy())
    assert direct.loc["k1", "p_10"] == pytest.approx(p[:2].mean())       # parcel-weighted mean
    assert direct.loc["k2", "handoff_imputed"]
    hubs = pd.DataFrame({"hub_id": ["H_BA"], "state": ["BA"], "region_code": ["NE"]})
    routes = pd.DataFrame({"flow_id": ["k1", "k2"], "hub_id": ["H_BA"] * 2, "origin_state": ["SP"] * 2,
                           "km_hd": [40.0, 40.0]})
    lanes = pd.DataFrame({"origin_state": ["SP"], "hub_id": ["H_BA"], "road_km": [1300.0]})
    hub = hub_service(c, sp, routes, hubs, lanes, values, (10, 21)).set_index(["flow_id", "hub_id"])
    tau = 7 / 6 + 2.0 + 0.5
    mu_h = transit_mu(c, pd.DataFrame([{"km": 40.0, "same_state": True, "origin_region": "NE", "dest_region": "NE"}]))["mu"][0]
    assert hub.loc[("k2", "H_BA"), "tau_days"] == pytest.approx(tau)
    assert hub.loc[("k2", "H_BA"), "p_10"] == pytest.approx(prob_within(c, [mu_h], [10 - 2.0 - tau])[0])
    assert (hub["p_21"] >= hub["p_10"]).all()


def test_transit_coef_errors():
    stored = pd.DataFrame({"term": list(RUN117), "estimate": list(RUN117.values())})
    with pytest.raises(NetworkInputError, match="residuals"):
        transit_coefs(FIT117, stored, RANGE116, [0.1, 0.2])              # fit row says 5
    with pytest.raises(NetworkInputError, match="ln_km"):
        transit_coefs({**FIT117, "n_resid": 5}, stored[stored["term"] != "ln_km"], RANGE116, TOY_RESID)
    with pytest.raises(NetworkInputError, match="handoff"):
        service_parcels(S_PP.drop(columns="handoff_days"))


# CN-83: the design shift re-derived from the stored month effects at another trend phi

FIT117_FULL = {**FIT117, "trend_phi": 1.0, "fit_last_month": date(2018, 7, 1), "base_month": date(2018, 5, 1)}


def test_design_shift_at_phi_cn83():
    jul, jun = RUN117["C(month)[T.2018-07]"], RUN117["C(month)[T.2018-06]"]
    assert design_shift_at(FIT117_FULL, RUN117, 1.0) == pytest.approx(FIT117["design_shift"], abs=1e-15)
    assert design_shift_at(FIT117_FULL, RUN117, 0.0) == jul                  # no further speed-up: July level
    assert design_shift_at(FIT117_FULL, RUN117, 0.5) == pytest.approx(jul + 0.5 * (jul - jun))
    as_text = {**FIT117_FULL, "fit_last_month": "2018-07-01", "base_month": "2018-05-01"}
    assert design_shift_at(as_text, RUN117, 0.0) == jul                      # dates read back as text work too
    # the fit's base month has effect 0: a window whose month before the last is the base month
    one_back = {**FIT117_FULL, "fit_last_month": date(2018, 6, 1), "design_shift": 2 * jun}
    assert design_shift_at(one_back, RUN117, 0.0) == jun


def test_design_shift_at_errors_cn83():
    with pytest.raises(NetworkInputError, match="is not"):
        design_shift_at({**FIT117_FULL, "design_shift": -0.40}, RUN117, 0.0)       # not built from these effects
    with pytest.raises(NetworkInputError, match="lacks trend_phi"):
        design_shift_at({k: v for k, v in FIT117_FULL.items() if k != "trend_phi"}, RUN117, 0.0)
    with pytest.raises(NetworkInputError, match=r"in \[0, 1\]"):
        design_shift_at(FIT117_FULL, RUN117, 1.5)
    with pytest.raises(NetworkInputError, match=r"month effect C\(month\)\[T.2018-06\]"):
        design_shift_at(FIT117_FULL, {k: v for k, v in RUN117.items() if "2018-06" not in k}, 0.0)


def test_transit_coefs_design_phi_cn83():
    stored = pd.DataFrame({"term": list(RUN117), "estimate": list(RUN117.values())})
    keep = transit_coefs(FIT117_FULL, stored, RANGE116, TOY_RESID)
    held = transit_coefs(FIT117_FULL, stored, RANGE116, TOY_RESID, design_phi=0.0)
    assert keep.design_shift == FIT117["design_shift"]
    assert held.design_shift == RUN117["C(month)[T.2018-07]"]
    assert (held.params, held.resid, held.range_km) == (keep.params, keep.resid, keep.range_km)


# ---- Piece 7: read_inputs and build_inputs end to end on a small network ----

def _frames():
    flows = pd.DataFrame({
        "flow_id": ["SP_010", "SP_400", "PR_400"], "origin_state": ["SP", "SP", "PR"],
        "dest_cep3": ["010", "400", "400"], "dest_state": ["SP", "BA", "BA"], "dest_region": ["SE", "NE", "NE"],
        "shipments": [3, 2, 1], "actual_kg": [6.0, 4.0, 3.0], "billable_kg": [8.0, 6.0, 4.0],
        "freight_paid": [45.0, 80.0, 50.0]})
    parcels = pd.DataFrame({
        "origin_state": ["SP"] * 5 + ["PR"], "dest_cep3": ["010"] * 3 + ["400"] * 2 + ["400"],
        "dest_state": ["SP"] * 3 + ["BA"] * 3, "origin_region": ["SE"] * 5 + ["S"],
        "dest_region": ["SE"] * 3 + ["NE"] * 3, "n_items": [1, 1, 2, 1, 1, 1],
        "actual_kg": [2.0, 2.0, 2.0, 2.0, 2.0, 3.0], "distance_km": [15.0, 20.0, 12.0, 1500.0, 1480.0, 1900.0],
        "handoff_days": [1.0, 2.0, 1.5, 2.0, None, 3.0]})
    summary = pd.DataFrame({"series": ["ALL", "N", "NE", "CO", "SE", "S"], "g_low": [0.9] * 6,
                            "g_central": [1.0, 1.0, 1.1, 1.0, 1.05, 1.0], "g_high": [1.1] * 6})
    hubs = pd.DataFrame({"hub_id": ["H_SP", "H_BA", "H_AC"], "city": ["sao paulo", "salvador", "rio branco"],
                         "state": ["SP", "BA", "AC"], "region_code": ["SE", "NE", "N"],
                         "state_kg_share": [0.40, 0.05, 0.001]})
    d_oh = pd.DataFrame({"origin_state": ["SP", "SP", "SP", "PR", "PR", "PR"], "hub_id": ["H_SP", "H_BA", "H_AC"] * 2,
                         "gc_km": [10.0, 1450.0, 2700.0, 340.0, 1750.0, 2400.0]})
    d_hd = pd.DataFrame({"hub_id": ["H_SP", "H_SP", "H_BA", "H_BA", "H_AC", "H_AC"], "cep3": ["010", "400"] * 3,
                         "gc_km": [5.0, 1450.0, 1450.0, 30.0, 2700.0, 3000.0]})
    d_od = pd.DataFrame({"origin_state": ["SP", "SP", "PR", "PR"], "cep3": ["010", "400", "010", "400"],
                         "gc_km": [12.0, 1460.0, 340.0, 1760.0]})
    return {
        "flows": flows, "parcels": parcels, "forecast_summary": summary, "hub_candidate": hubs,
        "dist_origin_hub": d_oh, "dist_hub_cep3": d_hd, "dist_origin_cep3": d_od,
        "origin_gateway": pd.DataFrame({"origin_state": ["SP", "PR"], "region_code": ["SE", "S"]}),
        "tariff": BANDS, "freight_fit": pd.DataFrame([FIT116]),
        "freight_coef": pd.DataFrame({"term": list(RUN116), "estimate": list(RUN116.values())}),
        "freight_range": RANGE116, "transit_fit": pd.DataFrame([{**FIT117, "n_resid": 5}]),
        "transit_coef": pd.DataFrame({"term": list(RUN117), "estimate": list(RUN117.values())}),
        "transit_range": RANGE116, "transit_resid": pd.DataFrame({"resid": TOY_RESID})}


def test_build_inputs_end_to_end(values):
    ni = build_inputs(_frames(), values, RENT)
    assert ni.passed, ni.checks
    assert ni.hubs["hub_id"].tolist() == ["H_BA", "H_SP"]                 # H_AC below 0.5% of kg
    # SP_400 and PR_400 via H_BA: 30 km last leg, detours within 1.3 ; SP_010 via H_SP
    assert sorted(zip(ni.routes["flow_id"], ni.routes["hub_id"])) == [("PR_400", "H_BA"), ("SP_010", "H_SP"), ("SP_400", "H_BA")]
    s = ni.summary
    assert s["design_shipments"] == pytest.approx(3 * 1.05 + 2 * 1.1 + 1 * 1.1)
    assert s["m0_cost"] == pytest.approx(ni.commodities["c_dir"].sum())
    assert s["observed_base_freight"] == 175.0
    assert 0 <= s["m0_service_5"] <= s["m0_service_21"] <= 1
    assert ni.commodities.set_index("flow_id").loc["SP_400", "handoff_imputed"] == False   # one parcel has a handoff


def test_build_inputs_volume_and_threshold(values):
    base = build_inputs(_frames(), values, RENT)
    big = build_inputs(_frames(), values, RENT, volume=10.0, threshold_share=0.0)
    assert big.summary["m0_cost"] == pytest.approx(10 * base.summary["m0_cost"])  # costs scale with V
    assert big.summary["candidate_hubs"] == 3 and big.passed
    assert big.settings["threshold_share"] == 0.0


def test_build_inputs_transit_phi_changes_only_service_cn83(values):
    frames = {**_frames(), "transit_fit": pd.DataFrame([{**FIT117_FULL, "n_resid": 5}])}
    base = build_inputs(frames, values, RENT)
    same = build_inputs(frames, values, RENT, transit_phi=1.0)               # the stored phi: identical inputs
    held = build_inputs(frames, values, RENT, transit_phi=0.0)
    p_cols = [f"p_{d}" for d in (5, 7, 10, 14, 21)]
    assert base.passed and held.passed
    pd.testing.assert_frame_equal(same.commodities, base.commodities)
    pd.testing.assert_frame_equal(same.routes, base.routes)
    for got, ref in ((held.commodities, base.commodities), (held.routes, base.routes)):
        assert got.drop(columns=p_cols).equals(ref.drop(columns=p_cols))      # costs, volumes, routes unchanged
        assert (got[p_cols].to_numpy() <= ref[p_cols].to_numpy() + 1e-12).all()  # slower transit: never more on time
    assert held.summary["m0_cost"] == base.summary["m0_cost"]
    assert held.summary["m0_service_10"] <= base.summary["m0_service_10"]


def test_read_inputs_converts_decimals_and_passes_runs():
    from decimal import Decimal
    seen = {}

    def fake_read(sql, params):
        seen[sql] = params
        return pd.DataFrame({"x": [Decimal("1.50"), None], "y": ["a", "b"]})
    frames = read_inputs(fake_read, 116, 117, 191)
    assert set(frames) == set(INPUT_QUERIES)
    assert frames["flows"]["x"].dtype == float and frames["flows"]["y"].dtype == object
    assert seen[INPUT_QUERIES["freight_coef"]] == {"freight_run": 116}
    assert seen[INPUT_QUERIES["transit_resid"]] == {"transit_run": 117}
    assert seen[INPUT_QUERIES["forecast_summary"]] == {"forecast_run": 191}
    assert seen[INPUT_QUERIES["flows"]] == {}
    with pytest.raises(NetworkInputError, match="empty"):
        read_inputs(lambda sql, params: pd.DataFrame(), 116, 117, 191)


# ---- Piece 8: rows for the model tables ----

def test_storage_rows(values):
    ni = build_inputs(_frames(), values, RENT)
    rows = storage_rows(ni, {"fit-freight": 116, "fit-transit": 117, "forecast": 191}, RENT)
    assert {t: len(r) for t, r in rows.items()} == {
        "network_input": 1, "network_hub": 4, "network_lane": 4, "network_commodity": 3, "route_option": 6}
    head = rows["network_input"][0]
    assert (head["freight_run_id"], head["n_checks"], head["failed_checks"]) == (116, 14, None)
    assert head["m0_cost"] == pytest.approx(ni.summary["m0_cost"])
    direct = [r for r in rows["route_option"] if r["route"] == "direct"]
    via = [r for r in rows["route_option"] if r["route"] != "direct"]
    assert len(direct) == 3 and all(r["hub_id"] is None and r["km_od"] is None and r["tau_days"] == 0 for r in direct)
    assert all(r["route"] == r["hub_id"] and r["tau_days"] > 0 and r["in_range"] for r in via)
    assert sorted(r["parcel_cost"] for r in direct) == pytest.approx(sorted(ni.commodities["c_dir"]))
    sizes = {(h["hub_id"], h["size"]): h["fixed_cost"] for h in rows["network_hub"]}
    assert sizes[("H_SP", "S")] == pytest.approx(ni.costs.hub("S").fixed_cost)


def test_storage_rows_lists_failed_checks(values):
    import dataclasses
    ni = build_inputs(_frames(), values, RENT)
    bad = dataclasses.replace(ni, checks={**ni.checks, "recon_base_shipments": False})
    head = storage_rows(bad, {"fit-freight": 1, "fit-transit": 2, "forecast": 3}, RENT)["network_input"][0]
    assert head["failed_checks"] == "recon_base_shipments" and not bad.passed
    with pytest.raises(NetworkInputError, match="stores D"):
        storage_rows(dataclasses.replace(ni, settings={**ni.settings, "d_values": (5, 7)}), {}, RENT)
