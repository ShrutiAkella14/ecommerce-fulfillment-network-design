"""Network-model inputs (spec Sec. 12-13; Phase 8 step 13; docs/model_formulation.md).

Builds every number the hub model needs. Pieces so far: 1 derived costs; 2 commodities
and design-year volumes; 3 candidate hubs and route pruning; 4 linehaul trip cost;
5 direct and last-leg parcel costs (freight model); 6 P(lead time <= D) per route;
7 read_inputs and build_inputs (NetworkInputs, gate checks, summary); 8 storage_rows.

parameters.yaml holds only inputs; the quantities below are derived here, never typed:
  * truck payload Q in billable (cubic) kg = trailer m3 x (1e6 / cubic divisor)   (CN-38)
  * kg per truck trip = Q x load factor
  * loaded labour cost = minimum wage x wage ratio x (1 + employer charges)       (CN-39)
  * hub handling c_hd = loaded cost per worker-day / parcels per worker-day        (CN-39)
  * first mile c_fm = one collection route (ANTT rate x axles x km) / parcels     (CN-39)
  * c_hd and c_fm stay per parcel: the model charges them x n_k                    (CN-72)
  * minimum trips per active lane F_min = departures per week x 52
  * hub fixed cost F_s = area x rent x 12 x (1 + occupancy add-on)
                         + fixed staff x loaded cost x 12                          (CN-39)
  * hub capacity K_s = area x parcels per m2 per day x operating days (parcels/yr)

Database values (rent, ANTT rate) are passed in as numbers, so everything here is pure.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from hubnet.params import Param
from hubnet.transit_model import D_VALUES

SIZES = ("S", "L")
WEEKS_PER_YEAR = 52
MONTHS_PER_YEAR = 12
CM3_PER_M3 = 1_000_000

REQUIRED_INPUTS = (
    "linehaul.trailer_volume_m3", "parcel.cubic_divisor_cm3_per_kg", "linehaul.load_factor",
    "labor.minimum_wage_brl_month", "labor.wage_to_minimum_ratio", "labor.employer_charge_rate",
    "labor.workdays_per_month", "hub.handling_parcels_per_worker_day",
    "firstmile.route_km_per_day", "firstmile.axles", "firstmile.parcels_per_route",
    "network.departures_per_week", "hub.area_m2_s", "hub.area_m2_l",
    "hub.throughput_parcels_per_m2_day", "hub.operating_days_per_year",
    "hub.occupancy_addon_share", "hub.fixed_staff_fte_s", "hub.fixed_staff_fte_l",
)


class NetworkInputError(ValueError):
    """An input needed by the network model is missing or outside its valid range."""


@dataclass(frozen=True)
class HubSize:
    size: str
    area_m2: float
    rent_cost: float           # area x rent x 12, BRL/yr
    occupancy_cost: float      # rent cost x occupancy add-on share, BRL/yr
    staff_cost: float          # fixed FTE x loaded cost x 12, BRL/yr
    capacity_parcels: float    # K_s, parcels/yr

    @property
    def fixed_cost(self) -> float:
        """F_s, BRL/yr."""
        return self.rent_cost + self.occupancy_cost + self.staff_cost


@dataclass(frozen=True)
class DerivedCosts:
    truck_payload_kg: float          # Q, billable kg
    load_factor: float               # LF
    loaded_cost_worker_month: float  # BRL
    loaded_cost_worker_day: float    # BRL
    handling_per_parcel: float       # c_hd, BRL/parcel
    first_mile_route_cost: float     # one daily collection route, BRL
    first_mile_per_parcel: float     # c_fm, BRL/parcel
    min_trips_per_year: float        # F_min
    hubs: tuple[HubSize, ...]

    @property
    def kg_per_trip(self) -> float:
        """Q x LF: billable kg one truck trip carries."""
        return self.truck_payload_kg * self.load_factor

    @property
    def parcel_cost(self) -> float:
        """c_fm + c_hd, BRL/parcel (charged x n_k, CN-72)."""
        return self.first_mile_per_parcel + self.handling_per_parcel

    def hub(self, size: str) -> HubSize:
        for h in self.hubs:
            if h.size == size:
                return h
        raise NetworkInputError(f"unknown hub size {size!r}")


def typed_values(params: Mapping[str, Param], which: str = "value") -> dict[str, float]:
    """Plain numbers for every typed (non-pointer) parameter: its value, low or high."""
    if which not in ("value", "low", "high"):
        raise NetworkInputError(f"which must be value, low or high, got {which!r}")
    return {name: getattr(p, which) for name, p in params.items() if not p.is_pointer}


def _positive(name: str, x: float) -> float:
    if x is None or not x > 0:
        raise NetworkInputError(f"{name} must be > 0, got {x!r}")
    return float(x)


def derived_costs(values: Mapping[str, float], rent_brl_m2_month: float,
                  firstmile_rate_brl_km_axle: float) -> DerivedCosts:
    """Derive the model's cost constants from parameter values and two database numbers."""
    missing = [k for k in REQUIRED_INPUTS if k not in values]
    if missing:
        raise NetworkInputError(f"missing inputs: {', '.join(missing)}")
    v = {k: _positive(k, values[k]) for k in REQUIRED_INPUTS}
    if v["linehaul.load_factor"] > 1:
        raise NetworkInputError("linehaul.load_factor must be <= 1")
    rent = _positive("rent_brl_m2_month", rent_brl_m2_month)
    rate = _positive("firstmile_rate_brl_km_axle", firstmile_rate_brl_km_axle)

    payload = v["linehaul.trailer_volume_m3"] * CM3_PER_M3 / v["parcel.cubic_divisor_cm3_per_kg"]
    month = (v["labor.minimum_wage_brl_month"] * v["labor.wage_to_minimum_ratio"]
             * (1 + v["labor.employer_charge_rate"]))
    day = month / v["labor.workdays_per_month"]
    route = rate * v["firstmile.axles"] * v["firstmile.route_km_per_day"]

    hubs = []
    for size in SIZES:
        area = v[f"hub.area_m2_{size.lower()}"]
        rent_cost = area * rent * MONTHS_PER_YEAR
        hubs.append(HubSize(
            size=size,
            area_m2=area,
            rent_cost=rent_cost,
            occupancy_cost=rent_cost * v["hub.occupancy_addon_share"],
            staff_cost=v[f"hub.fixed_staff_fte_{size.lower()}"] * month * MONTHS_PER_YEAR,
            capacity_parcels=area * v["hub.throughput_parcels_per_m2_day"] * v["hub.operating_days_per_year"],
        ))

    return DerivedCosts(
        truck_payload_kg=payload,
        load_factor=v["linehaul.load_factor"],
        loaded_cost_worker_month=month,
        loaded_cost_worker_day=day,
        handling_per_parcel=day / v["hub.handling_parcels_per_worker_day"],
        first_mile_route_cost=route,
        first_mile_per_parcel=route / v["firstmile.parcels_per_route"],
        min_trips_per_year=v["network.departures_per_week"] * WEEKS_PER_YEAR,
        hubs=tuple(hubs),
    )


# ---- Piece 2: commodities and design-year volumes (spec Sec. 9 and 12) ----
#
# A commodity k is one base-year flow: origin seller state x destination CEP3 zone
# (mart.od_flow_base_year, which check C03 proves equal to core). Its design-year volume is
#   n_k = base shipments x g(destination region) x V
#   w_k = base billable kg x g x V   (trucks and hub capacity, CN-38)
#   actual kg = base actual kg x g x V   (freight prices; FM1 is fitted on actual kg)
# so each commodity keeps its own base-year kg per shipment (spec Sec. 9 kg rule).
# g is a ratio from the forecast (model.forecast_summary): the forecast counts demand
# shipments, the flows count delivered parcels, so only the growth ratio is transferred.

REGIONS = ("N", "NE", "CO", "SE", "S")
GROWTH_COLUMNS = {"low": "g_low", "central": "g_central", "high": "g_high"}
FLOW_COLUMNS = ("flow_id", "origin_state", "dest_cep3", "dest_state", "dest_region",
                "shipments", "actual_kg", "billable_kg", "freight_paid")


def growth_by_region(summary: pd.DataFrame, case: str = "central") -> dict[str, float]:
    """Regional growth multipliers g_r from forecast_summary rows (series ALL is ignored)."""
    if case not in GROWTH_COLUMNS:
        raise NetworkInputError(f"growth case must be one of {tuple(GROWTH_COLUMNS)}, got {case!r}")
    rows = summary[summary["series"].isin(REGIONS)]
    if rows["series"].duplicated().any():
        raise NetworkInputError("forecast summary has a region more than once")
    growth = {str(r): float(g) for r, g in zip(rows["series"], rows[GROWTH_COLUMNS[case]])}
    missing = [r for r in REGIONS if r not in growth]
    if missing:
        raise NetworkInputError(f"forecast summary has no growth for regions: {', '.join(missing)}")
    for r, g in growth.items():
        _positive(f"g[{r}]", g)
    return growth


def commodities(flows: pd.DataFrame, growth: Mapping[str, float], volume: float = 1.0) -> pd.DataFrame:
    """One row per commodity with base-year and design-year volumes (n, w, actual kg)."""
    missing = [c for c in FLOW_COLUMNS if c not in flows.columns]
    if missing:
        raise NetworkInputError(f"flows lack columns: {', '.join(missing)}")
    volume = _positive("volume multiplier V", volume)
    if flows.duplicated(["origin_state", "dest_cep3"]).any():
        raise NetworkInputError("flows repeat an (origin_state, dest_cep3) pair")
    unknown = sorted(set(flows["dest_region"]) - set(growth))
    if unknown:
        raise NetworkInputError(f"no growth for destination regions: {', '.join(unknown)}")
    if (flows["shipments"] <= 0).any() or (flows["billable_kg"] <= 0).any():
        raise NetworkInputError("every flow needs shipments > 0 and billable_kg > 0")

    out = flows.loc[:, list(FLOW_COLUMNS)].copy()
    out = out.rename(columns={"shipments": "base_shipments", "actual_kg": "base_actual_kg",
                              "billable_kg": "base_billable_kg", "freight_paid": "base_freight_paid"})
    for col in ("base_shipments", "base_actual_kg", "base_billable_kg", "base_freight_paid"):
        out[col] = out[col].astype(float)
    out["g"] = out["dest_region"].map(growth).astype(float)
    scale = out["g"] * volume
    out["n"] = out["base_shipments"] * scale
    out["w"] = out["base_billable_kg"] * scale
    out["actual_kg"] = out["base_actual_kg"] * scale
    return out.sort_values(["origin_state", "dest_cep3"]).reset_index(drop=True)


def reconcile_commodities(comm: pd.DataFrame, flows: pd.DataFrame, growth: Mapping[str, float],
                          volume: float = 1.0, rel_tol: float = 1e-9) -> dict[str, bool]:
    """Gate for step 13: commodities carry exactly the mart's base year, scaled region by region."""
    def close(a: float, b: float) -> bool:
        return abs(a - b) <= rel_tol * max(1.0, abs(b))

    by_region = flows.groupby("dest_region")[["shipments", "billable_kg"]].sum()
    expected_n = sum(growth[r] * volume * float(by_region.loc[r, "shipments"]) for r in by_region.index)
    expected_w = sum(growth[r] * volume * float(by_region.loc[r, "billable_kg"]) for r in by_region.index)
    return {
        "same_commodities": len(comm) == len(flows)
            and set(zip(comm["origin_state"], comm["dest_cep3"])) == set(zip(flows["origin_state"], flows["dest_cep3"])),
        "base_shipments": close(comm["base_shipments"].sum(), float(flows["shipments"].sum())),
        "base_billable_kg": close(comm["base_billable_kg"].sum(), float(flows["billable_kg"].sum())),
        "base_actual_kg": close(comm["base_actual_kg"].sum(), float(flows["actual_kg"].sum())),
        "base_freight_paid": close(comm["base_freight_paid"].sum(), float(flows["freight_paid"].sum())),
        "design_shipments": close(comm["n"].sum(), expected_n),
        "design_billable_kg": close(comm["w"].sum(), expected_w),
        "kg_per_shipment_kept": bool(((comm["w"] / comm["n"]) - (comm["base_billable_kg"] / comm["base_shipments"])).abs().max() < 1e-9),
    }


# ---- Piece 3: candidate hubs and route pruning (spec Sec. 13 steps 3 and 6) ----
#
# core.hub_candidate holds the top city of every state; the share threshold is applied here, so
# the candidate-threshold check (Sec. 13 step 8) is one argument (threshold 0).
# A hub h is allowed for commodity k = (o, d) when
#   km(h, d) <= L_max                     (the hub is near the customer)
#   km(o, h) + km(h, d) <= rho x km(o, d)  (the detour adds at most rho - 1)
# Distances are the great-circle km stored in core (dist_origin_hub, dist_hub_cep3,
# dist_origin_cep3); L_max is compared with great-circle km. Circuity cancels in the detour
# ratio. The pruning check (Sec. 13 step 7) re-solves with L_max 900 and rho 1.6.
# A missing distance is an error, never a silently dropped route.

def candidate_hubs(candidates: pd.DataFrame, threshold_share: float) -> pd.DataFrame:
    """Candidate hubs whose state receives at least threshold_share of national base-year kg."""
    if not 0 <= threshold_share < 1:
        raise NetworkInputError(f"candidate threshold must be in [0, 1), got {threshold_share!r}")
    if candidates["hub_id"].duplicated().any():
        raise NetworkInputError("hub_candidate repeats a hub_id")
    keep = candidates[candidates["state_kg_share"] >= threshold_share]
    if keep.empty:
        raise NetworkInputError(f"no candidate hub reaches the threshold {threshold_share}")
    return keep.sort_values("hub_id").reset_index(drop=True)


def _lookup(left: pd.DataFrame, dist: pd.DataFrame, keys: list[str], name: str) -> pd.DataFrame:
    if dist.duplicated(keys).any():
        raise NetworkInputError(f"{name} repeats a key")
    out = left.merge(dist.loc[:, keys + ["gc_km"]].rename(columns={"gc_km": name}), on=keys, how="left")
    if out[name].isna().any():
        bad = out.loc[out[name].isna(), keys].drop_duplicates().head(3).to_dict("records")
        raise NetworkInputError(f"missing {name} for {bad}")
    out[name] = out[name].astype(float)
    return out


def allowed_routes(comm: pd.DataFrame, hubs: pd.DataFrame, dist_origin_hub: pd.DataFrame,
                   dist_hub_cep3: pd.DataFrame, dist_origin_cep3: pd.DataFrame,
                   l_max_km: float, rho: float) -> pd.DataFrame:
    """Every allowed (commodity, hub) pair with its three great-circle distances."""
    l_max_km = _positive("l_max_km", l_max_km)
    if not rho >= 1:
        raise NetworkInputError(f"rho must be >= 1, got {rho!r}")
    pairs = comm.loc[:, ["flow_id", "origin_state", "dest_cep3"]].merge(
        hubs.loc[:, ["hub_id"]], how="cross")
    pairs = _lookup(pairs, dist_origin_hub, ["origin_state", "hub_id"], "km_oh")
    pairs = _lookup(pairs, dist_hub_cep3.rename(columns={"cep3": "dest_cep3"}), ["hub_id", "dest_cep3"], "km_hd")
    pairs = _lookup(pairs, dist_origin_cep3.rename(columns={"cep3": "dest_cep3"}), ["origin_state", "dest_cep3"], "km_od")
    ok = (pairs["km_hd"] <= l_max_km) & (pairs["km_oh"] + pairs["km_hd"] <= rho * pairs["km_od"])
    return pairs[ok].sort_values(["flow_id", "hub_id"]).reset_index(drop=True)


def route_summary(comm: pd.DataFrame, routes: pd.DataFrame) -> dict[str, float]:
    """How much of the network the pruned routes can reach (reported, not gated)."""
    per_k = routes.groupby("flow_id").size()
    reach = comm["flow_id"].isin(per_k.index)
    return {
        "commodities": float(len(comm)),
        "commodities_with_hub_option": float(reach.sum()),
        "routes": float(len(routes)),
        "max_hubs_per_commodity": float(per_k.max()) if len(per_k) else 0.0,
        "share_of_shipments_with_option": float(comm.loc[reach, "n"].sum() / comm["n"].sum()),
        "share_of_billable_kg_with_option": float(comm.loc[reach, "w"].sum() / comm["w"].sum()),
    }


# ---- Piece 4: linehaul trip cost T_oh and the first-mile rate (D6 / CN-33, D8) ----
#
# ANTT Res. 5.820/2018 general cargo: a minimum price per km per loaded axle, by distance band
# (ref.v_linehaul_tariff_base_year, base-year reais). Bands are whole km (1-100, 101-200, ...),
# so a trip of d km uses the band containing ceil(d). Beyond the last band: the last band's rate
# (rules: linehaul.beyond_table = last_band). Loading is included in the rate (charge 0).
#   road km d        = great-circle km x circuity
#   loaded return    = d x rate(d) x axles                 (the truck finds return cargo)
#   empty return     = 2d x rate(2d) x axles               (D6: double the route's band)
#   T_oh             = (1 - e) x loaded + e x empty,  e = linehaul.empty_return_share
# The first-mile collection route (firstmile.route_km_per_day) is priced with the same table.

BEYOND_RULES = ("last_band",)


def check_tariff(bands: pd.DataFrame) -> pd.DataFrame:
    """Tariff bands sorted and verified contiguous from 1 km with positive rates."""
    b = bands.loc[:, ["km_from", "km_to", "rate_base_year"]].astype(float).sort_values("km_from")
    b = b.reset_index(drop=True)
    if b.empty or b.loc[0, "km_from"] != 1:
        raise NetworkInputError("tariff must start at 1 km")
    if ((b["km_from"].iloc[1:].to_numpy() - b["km_to"].iloc[:-1].to_numpy()) != 1).any():
        raise NetworkInputError("tariff bands must be contiguous (next km_from = km_to + 1)")
    if (b["km_to"] < b["km_from"]).any() or (b["rate_base_year"] <= 0).any():
        raise NetworkInputError("tariff bands need km_to >= km_from and rate > 0")
    return b


def tariff_rate(bands: pd.DataFrame, km, beyond: str = "last_band"):
    """Rate (BRL per km per axle) of the band containing ceil(km); km may be a number or an array."""
    if beyond not in BEYOND_RULES:
        raise NetworkInputError(f"unknown beyond-table rule {beyond!r}")
    b = check_tariff(bands)
    km_arr = np.ceil(np.atleast_1d(np.asarray(km, dtype=float)))
    if (km_arr < 1).any():
        raise NetworkInputError("tariff_rate needs km > 0")
    idx = np.searchsorted(b["km_to"].to_numpy(), km_arr, side="left")
    idx = np.minimum(idx, len(b) - 1)                     # last_band beyond the table
    rates = b["rate_base_year"].to_numpy()[idx]
    return rates if np.ndim(km) else float(rates[0])


def trip_cost(bands: pd.DataFrame, road_km, axles: float, empty_return_share: float):
    """T for one trip of road_km: loaded and empty-return prices mixed by the empty share."""
    if not 0 <= empty_return_share <= 1:
        raise NetworkInputError(f"empty_return_share must be in [0, 1], got {empty_return_share!r}")
    axles = _positive("axles", axles)
    d = np.atleast_1d(np.asarray(road_km, dtype=float))
    if (d < 0).any():
        raise NetworkInputError("road_km must be >= 0")
    cost = np.zeros_like(d)
    pos = d > 0
    if pos.any():
        loaded = d[pos] * tariff_rate(bands, d[pos]) * axles
        empty = 2 * d[pos] * tariff_rate(bands, 2 * d[pos]) * axles
        cost[pos] = (1 - empty_return_share) * loaded + empty_return_share * empty
    return cost if np.ndim(road_km) else float(cost[0])


def firstmile_rate(bands: pd.DataFrame, values: Mapping[str, float]) -> float:
    """ANTT rate for one first-mile collection route (passed to derived_costs)."""
    return tariff_rate(bands, _positive("firstmile.route_km_per_day", values["firstmile.route_km_per_day"]))


def lane_costs(dist_origin_hub: pd.DataFrame, hubs: pd.DataFrame, bands: pd.DataFrame,
               values: Mapping[str, float]) -> pd.DataFrame:
    """One row per (origin, candidate hub) lane: great-circle km, road km and trip cost T_oh."""
    circuity = _positive("linehaul.circuity", values["linehaul.circuity"])
    lanes = dist_origin_hub.loc[dist_origin_hub["hub_id"].isin(hubs["hub_id"]),
                                ["origin_state", "hub_id", "gc_km"]].copy()
    missing = set(hubs["hub_id"]) - set(lanes["hub_id"])
    if missing:
        raise NetworkInputError(f"no lanes to hubs: {', '.join(sorted(missing))}")
    if lanes.duplicated(["origin_state", "hub_id"]).any():
        raise NetworkInputError("dist_origin_hub repeats a lane")
    lanes["gc_km"] = lanes["gc_km"].astype(float)
    lanes["road_km"] = lanes["gc_km"] * circuity
    lanes["trip_cost"] = trip_cost(bands, lanes["road_km"].to_numpy(), values["linehaul.axles"],
                                   values["linehaul.empty_return_share"])
    return lanes.sort_values(["origin_state", "hub_id"]).reset_index(drop=True)


# ---- Piece 5: direct and last-leg parcel costs from the freight model (spec Sec. 10) ----
#
# FM1 is rebuilt from its stored coefficients (model.freight_fit_coef) with exactly the features of
# freight_model.prepare: ln(actual kg); ln(max(km, floor)); hinges max(ln km - ln knot, 0);
# same_state 0/1; ln(n_items); origin and destination region effects (reference region CO).
# Parcels are priced at the base month (month effect 0) x the design level factor (CN-56):
#   price = exp(log shape) x design_level_factor
# C_dir_k  = sum over k's base-year parcels of the direct price (seller zip -> customer zip km),
# C_last_kh = the same parcels priced from hub h: km = hub -> zone centroid, same_state = (hub state
#            = customer state), origin region = hub region;  both x (n_k / base shipments) = g x V.
# CN-73 (a): a commodity with no model-frame parcel is priced at commodity level (its own kg per
#            parcel, 1 item, km = origin gateway -> zone centroid), counted as a fallback.
# CN-73 (b): an origin or destination region with no coefficient (none in the fit window) gets the
#            reference effect 0 and is flagged.
# Range guard (Sec. 10): a leg whose model km is outside the fit range for its same_state value is
# flagged; hub options with an out-of-range last leg are excluded when the inputs are assembled.

REFERENCE_REGION = "CO"
PARCEL_COLUMNS = ("origin_state", "dest_cep3", "dest_state", "origin_region", "dest_region",
                  "n_items", "actual_kg", "distance_km")


@dataclass(frozen=True)
class FreightCoefs:
    params: dict[str, float]
    knots_km: tuple[int, ...]
    floor_km: float
    level: float
    range_km: dict[bool, tuple[float, float]]    # same_state -> (min, max) model km in the fit


def freight_coefs(fit_row: Mapping, coef: pd.DataFrame, ranges: pd.DataFrame) -> FreightCoefs:
    """Validated FM1 coefficients from one stored freight run."""
    if fit_row["weight_col"] != "actual_kg":
        raise NetworkInputError(f"freight run uses {fit_row['weight_col']!r}; pricing expects actual_kg")
    params = {str(t): float(e) for t, e in zip(coef["term"], coef["estimate"])}
    knots = tuple(int(k) for k in fit_row["distance_knots_km"])
    needed = ["Intercept", "ln_kg", "ln_km", "same_state", "ln_items"] + [f"ln_km_over_{k}" for k in knots]
    missing = [t for t in needed if t not in params]
    if missing:
        raise NetworkInputError(f"freight coefficients lack terms: {', '.join(missing)}")
    for side in ("origin_region", "dest_region"):
        if f"C({side})[T.{REFERENCE_REGION}]" in params:
            raise NetworkInputError(f"{REFERENCE_REGION} must be the reference level of {side}")
    rng = {bool(s): (float(lo), float(hi)) for s, lo, hi in
           zip(ranges["same_state"], ranges["min_km"], ranges["max_km"])}
    if set(rng) != {False, True}:
        raise NetworkInputError("freight range needs rows for same_state true and false")
    return FreightCoefs(params, knots, _positive("distance_floor_km", float(fit_row["distance_floor_km"])),
                        _positive("design_level_factor", float(fit_row["design_level_factor"])), rng)


def _region_effect(c: FreightCoefs, side: str, regions: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    terms = regions.map(lambda r: c.params.get(f"C({side})[T.{r}]", np.nan)).astype(float)
    unseen = terms.isna() & (regions != REFERENCE_REGION)
    return terms.fillna(0.0).to_numpy(dtype=float), unseen.to_numpy()


def price_legs(c: FreightCoefs, legs: pd.DataFrame) -> pd.DataFrame:
    """Price parcel legs (actual_kg, km, same_state, origin_region, dest_region, n_items)."""
    kg = legs["actual_kg"].astype(float).to_numpy()
    if (~(kg > 0)).any():
        raise NetworkInputError("every priced leg needs actual_kg > 0")
    items = legs["n_items"].astype(float).to_numpy()
    if (items < 1).any():
        raise NetworkInputError("every priced leg needs n_items >= 1")
    same = legs["same_state"].astype(bool).to_numpy()
    model_km = np.maximum(legs["km"].astype(float).to_numpy(), c.floor_km)
    ln_km = np.log(model_km)
    p = c.params
    log = (p["Intercept"] + p["ln_kg"] * np.log(kg) + p["ln_km"] * ln_km
           + p["same_state"] * same + p["ln_items"] * np.log(items))
    for k in c.knots_km:
        log = log + p[f"ln_km_over_{k}"] * np.clip(ln_km - np.log(k), 0.0, None)
    o_eff, o_unseen = _region_effect(c, "origin_region", legs["origin_region"])
    d_eff, d_unseen = _region_effect(c, "dest_region", legs["dest_region"])
    lo = np.where(same, c.range_km[True][0], c.range_km[False][0])
    hi = np.where(same, c.range_km[True][1], c.range_km[False][1])
    return legs.assign(model_km=model_km, price=np.exp(log + o_eff + d_eff) * c.level,
                       unseen_region=o_unseen | d_unseen, out_of_range=(model_km < lo) | (model_km > hi))


def pricing_parcels(parcels: pd.DataFrame, comm: pd.DataFrame, dist_origin_cep3: pd.DataFrame,
                    origin_regions: Mapping[str, str]) -> pd.DataFrame:
    """Base-year parcels to price, one row each (weight 1), plus a CN-73 (a) row per missing commodity."""
    missing = [col for col in PARCEL_COLUMNS if col not in parcels.columns]
    if missing:
        raise NetworkInputError(f"parcels lack columns: {', '.join(missing)}")
    keep = list(PARCEL_COLUMNS) + (["handoff_days"] if "handoff_days" in parcels.columns else [])
    rows = parcels.loc[parcels["actual_kg"].notna(), keep].copy()
    rows = rows.merge(comm.loc[:, ["flow_id", "origin_state", "dest_cep3"]], on=["origin_state", "dest_cep3"], how="inner")
    rows["parcels"], rows["fallback"] = 1.0, False
    counts = rows.groupby("flow_id").size()
    have = comm[comm["flow_id"].isin(counts.index)]
    bad = have[have["base_shipments"].to_numpy() != counts.reindex(have["flow_id"]).to_numpy()]
    if not bad.empty:
        raise NetworkInputError(f"parcel counts differ from flows for {bad['flow_id'].head(3).tolist()}")
    fb = comm[~comm["flow_id"].isin(counts.index)]
    if not fb.empty:
        unknown = sorted(set(fb["origin_state"]) - set(origin_regions))
        if unknown:
            raise NetworkInputError(f"no region for origin states: {', '.join(unknown)}")
        km = fb.merge(dist_origin_cep3.rename(columns={"cep3": "dest_cep3"}), on=["origin_state", "dest_cep3"], how="left")
        if km["gc_km"].isna().any():
            raise NetworkInputError("missing gateway distance for a fallback commodity")
        rows = pd.concat([rows, pd.DataFrame({
            "origin_state": fb["origin_state"].to_numpy(), "dest_cep3": fb["dest_cep3"].to_numpy(),
            "dest_state": fb["dest_state"].to_numpy(),
            "origin_region": fb["origin_state"].map(origin_regions).to_numpy(),
            "dest_region": fb["dest_region"].to_numpy(), "n_items": 1,
            "actual_kg": (fb["base_actual_kg"] / fb["base_shipments"]).to_numpy(),
            "distance_km": km["gc_km"].astype(float).to_numpy(), "flow_id": fb["flow_id"].to_numpy(),
            "parcels": fb["base_shipments"].to_numpy(dtype=float), "fallback": True})], ignore_index=True)
    rows["same_state"] = rows["origin_state"] == rows["dest_state"]
    return rows.reset_index(drop=True)


def _scale(comm: pd.DataFrame) -> pd.Series:
    """g x V per commodity, read back from the design volumes (n_k / base shipments)."""
    return (comm["n"] / comm["base_shipments"]).set_axis(comm["flow_id"])


def direct_costs(c: FreightCoefs, parcels: pd.DataFrame, comm: pd.DataFrame) -> pd.DataFrame:
    """C_dir_k per commodity, with flag counts (fallback, unseen region, out of range)."""
    priced = price_legs(c, parcels.rename(columns={"distance_km": "km"}))
    priced["cost"] = priced["price"] * priced["parcels"]
    for flag in ("unseen_region", "out_of_range"):
        priced[f"{flag}_parcels"] = priced[flag] * priced["parcels"]
    out = priced.groupby("flow_id").agg(base_direct_cost=("cost", "sum"), fallback=("fallback", "any"),
                                        unseen_region_parcels=("unseen_region_parcels", "sum"),
                                        out_of_range_parcels=("out_of_range_parcels", "sum"))
    out["c_dir"] = out["base_direct_cost"] * _scale(comm).reindex(out.index)
    if len(out) != len(comm):
        raise NetworkInputError("direct costs do not cover every commodity")
    return out.reset_index()


def last_leg_costs(c: FreightCoefs, parcels: pd.DataFrame, comm: pd.DataFrame, routes: pd.DataFrame,
                   hubs: pd.DataFrame) -> pd.DataFrame:
    """C_last_kh per allowed route, priced from the hub, with range and unseen-region flags."""
    legs = routes.loc[:, ["flow_id", "hub_id", "km_hd"]].merge(
        hubs.loc[:, ["hub_id", "state", "region_code"]], on="hub_id", how="left")
    if legs["state"].isna().any():
        raise NetworkInputError("a route points to a hub that is not a candidate")
    legs = legs.merge(parcels.loc[:, ["flow_id", "dest_state", "dest_region", "n_items", "actual_kg", "parcels"]],
                      on="flow_id", how="inner")
    legs = legs.assign(km=legs["km_hd"], same_state=legs["state"] == legs["dest_state"],
                       origin_region=legs["region_code"])
    priced = price_legs(c, legs)
    priced["cost"] = priced["price"] * priced["parcels"]
    out = priced.groupby(["flow_id", "hub_id"]).agg(
        base_last_cost=("cost", "sum"), km_hd=("km_hd", "first"), same_state=("same_state", "first"),
        unseen_region=("unseen_region", "any"), out_of_range=("out_of_range", "any")).reset_index()
    out["c_last"] = out["base_last_cost"] * out["flow_id"].map(_scale(comm)).to_numpy()
    if len(out) != len(routes):
        raise NetworkInputError("last-leg costs do not cover every allowed route")
    return out


# ---- Piece 6: P(lead time <= D) for direct and hub routes (spec Sec. 11) ----
#
# TM1 is rebuilt from its stored coefficients (model.transit_fit_coef): ln(max(km, floor)),
# same_state 0/1, origin and destination region effects (reference CO; unseen regions get 0 and are
# flagged, CN-73 b). Design-year location: mu = shape at the base month + design_shift (CN-65/67).
# For a parcel with handoff h and extra route time tau (0 for direct):
#   room = D - h - tau ;  P = F(ln(max(room, min_transit_days)) - mu) if room > 0 else 0
# where F is the empirical distribution of the stored residuals (model.transit_resid).
# Hub route (Sec. 11): tau = 0.5 x headway (7 / departures per week, days) + road km o->h /
# (speed x driving hours per day) + dwell hours / 24; mu uses hub -> zone km, the hub-state
# same_state flag and the hub's region. Handoff stays as observed (sellers do not change).
# CN-74: p_kr is the parcel-weighted mean over k's priced base-year parcels that have a handoff;
# a commodity with none uses its origin state's median base-year handoff (flagged).
# CN-83: design_phi re-derives the design shift from the stored month effects,
#   shift = effect(last fit month) + phi x (effect(last) - effect(month before)),
# after proving that the stored phi gives back the stored design_shift; phi = 0 holds transit at the
# July 2018 level ("no further speed-up"). None (the default) uses the stored shift unchanged.


@dataclass(frozen=True)
class TransitCoefs:
    params: dict[str, float]
    floor_km: float
    min_transit_days: float
    design_shift: float
    resid: tuple[float, ...]                      # sorted residuals: the empirical distribution
    range_km: dict[bool, tuple[float, float]]


def _month(value) -> pd.Period:
    return pd.Period(str(value)[:7], "M")


def design_shift_at(fit_row: Mapping, params: Mapping[str, float], phi: float) -> float:
    """CN-83: the design shift at trend phi, from the stored month effects of the fit window.

    The stored phi must reproduce the stored design_shift, so the month effects are known to be the ones
    the shift was built from. Months are relative to the fit's base month (effect 0).
    """
    for key in ("trend_phi", "fit_last_month", "base_month", "design_shift"):
        if key not in fit_row:
            raise NetworkInputError(f"transit fit row lacks {key}: cannot re-derive the design shift")
    if not 0.0 <= float(phi) <= 1.0:
        raise NetworkInputError(f"design phi must be in [0, 1], got {phi}")
    base = _month(fit_row["base_month"])

    def effect(month: pd.Period) -> float:
        if month == base:
            return 0.0
        term = f"C(month)[T.{month.strftime('%Y-%m')}]"
        if term not in params:
            raise NetworkInputError(f"transit coefficients lack the month effect {term}")
        return params[term]

    last = _month(fit_row["fit_last_month"])
    g1, g2 = effect(last), effect(last - 1)
    stored = g1 + float(fit_row["trend_phi"]) * (g1 - g2)
    if abs(stored - float(fit_row["design_shift"])) > 1e-9:
        raise NetworkInputError(f"stored design_shift {float(fit_row['design_shift']):.12f} is not "
                                f"{g1:.12f} + {float(fit_row['trend_phi'])} x ({g1:.12f} - {g2:.12f})")
    return g1 + float(phi) * (g1 - g2)


def transit_coefs(fit_row: Mapping, coef: pd.DataFrame, ranges: pd.DataFrame, resid,
                  design_phi: float | None = None) -> TransitCoefs:
    """Validated TM1 coefficients, design shift and residual distribution from one stored run.

    design_phi (CN-83): None keeps the stored design shift; a number re-derives it at that trend phi.
    """
    params = {str(t): float(e) for t, e in zip(coef["term"], coef["estimate"])}
    missing = [t for t in ("Intercept", "ln_km", "same_state") if t not in params]
    if missing:
        raise NetworkInputError(f"transit coefficients lack terms: {', '.join(missing)}")
    for side in ("origin_region", "dest_region"):
        if f"C({side})[T.{REFERENCE_REGION}]" in params:
            raise NetworkInputError(f"{REFERENCE_REGION} must be the reference level of {side}")
    r = np.sort(np.asarray(resid, dtype=float))
    if r.size == 0 or ("n_resid" in fit_row and r.size != int(fit_row["n_resid"])):
        raise NetworkInputError(f"transit residuals: got {r.size}, fit row says {fit_row.get('n_resid')}")
    rng = {bool(s): (float(lo), float(hi)) for s, lo, hi in
           zip(ranges["same_state"], ranges["min_km"], ranges["max_km"])}
    if set(rng) != {False, True}:
        raise NetworkInputError("transit range needs rows for same_state true and false")
    shift = float(fit_row["design_shift"]) if design_phi is None else design_shift_at(fit_row, params, design_phi)
    return TransitCoefs(params, _positive("distance_floor_km", float(fit_row["distance_floor_km"])),
                        _positive("min_transit_days", float(fit_row["min_transit_days"])),
                        shift, tuple(r.tolist()), rng)


def transit_mu(c: TransitCoefs, legs: pd.DataFrame) -> pd.DataFrame:
    """Design-year log location mu for legs (km, same_state, origin_region, dest_region), with flags."""
    same = legs["same_state"].astype(bool).to_numpy()
    model_km = np.maximum(legs["km"].astype(float).to_numpy(), c.floor_km)
    p = c.params
    o_eff, o_unseen = _region_effect(c, "origin_region", legs["origin_region"])
    d_eff, d_unseen = _region_effect(c, "dest_region", legs["dest_region"])
    mu = p["Intercept"] + p["ln_km"] * np.log(model_km) + p["same_state"] * same + o_eff + d_eff + c.design_shift
    lo = np.where(same, c.range_km[True][0], c.range_km[False][0])
    hi = np.where(same, c.range_km[True][1], c.range_km[False][1])
    return legs.assign(mu=mu, unseen_region=o_unseen | d_unseen, out_of_range=(model_km < lo) | (model_km > hi))


def prob_within(c: TransitCoefs, mu, room) -> np.ndarray:
    """P(transit <= room) = F(ln(max(room, min transit)) - mu); 0 where room <= 0."""
    room = np.asarray(room, dtype=float)
    x = np.log(np.clip(room, c.min_transit_days, None)) - np.asarray(mu, dtype=float)
    resid = np.asarray(c.resid)
    return np.where(room > 0, np.searchsorted(resid, x, side="right") / resid.size, 0.0)


def expected_transit_days(c: TransitCoefs, mu) -> np.ndarray:
    """CN-84: E[max(T, min transit)] with T = exp(mu + e), e drawn evenly from the stored residuals.

    The same floor and the same residuals as prob_within, so a route's mean days (K29) and its on-time
    shares (K28) come from one distribution. Exact, not simulated: residuals are sorted once and the
    tail sum of exp(e) above the floor point is read with a binary search.
    """
    r = np.sort(np.asarray(c.resid, dtype=float))
    tail = np.append(np.cumsum(np.exp(r)[::-1])[::-1], 0.0)          # tail[i] = sum of exp(r_j), j >= i
    mu = np.asarray(mu, dtype=float)
    floored = np.searchsorted(r, np.log(c.min_transit_days) - mu, side="right")
    return (np.exp(mu) * tail[floored] + c.min_transit_days * floored) / r.size


def hub_tau_days(values: Mapping[str, float], road_km) -> np.ndarray:
    """Extra days on a hub route: truck wait (half a headway) + driving + hub dwell."""
    wait = 0.5 * 7.0 / _positive("network.departures_per_week", values["network.departures_per_week"])
    per_day = (_positive("linehaul.speed_kmh", values["linehaul.speed_kmh"])
               * _positive("linehaul.driving_hours_per_day", values["linehaul.driving_hours_per_day"]))
    dwell = _positive("hub.dwell_hours", values["hub.dwell_hours"]) / 24.0
    return wait + np.asarray(road_km, dtype=float) / per_day + dwell


def service_parcels(pp: pd.DataFrame) -> pd.DataFrame:
    """CN-74: parcels that carry a handoff; commodities with none get the origin-state median."""
    if "handoff_days" not in pp.columns:
        raise NetworkInputError("pricing parcels carry no handoff_days")
    has = pp["handoff_days"].notna()
    k_has = has.groupby(pp["flow_id"]).transform("any")
    med = pp.loc[has].groupby("origin_state")["handoff_days"].median()
    out = pp[has | ~k_has].copy()
    imputed = out["handoff_days"].isna()
    out.loc[imputed, "handoff_days"] = out.loc[imputed, "origin_state"].map(med)
    if out["handoff_days"].isna().any():
        raise NetworkInputError("no observed handoff in an origin state that needs one")
    out["handoff_days"] = out["handoff_days"].astype(float)
    out["handoff_imputed"] = imputed
    return out.reset_index(drop=True)


def _weighted_p(frame: pd.DataFrame, keys: list[str], d_values) -> pd.DataFrame:
    w = frame["parcels"]
    agg = {f"p_{d}": (frame[f"p_{d}"] * w).groupby([frame[k] for k in keys]).sum() / w.groupby([frame[k] for k in keys]).sum()
           for d in d_values}
    out = pd.DataFrame(agg)
    flags = frame.groupby(keys).agg(handoff_imputed=("handoff_imputed", "any"),
                                    unseen_region=("unseen_region", "any"), out_of_range=("out_of_range", "any"))
    return out.join(flags).reset_index()


def direct_legs(c: TransitCoefs, sp: pd.DataFrame) -> pd.DataFrame:
    """One row per service parcel on its direct leg (seller zip to customer zip) with its location mu."""
    return transit_mu(c, sp.rename(columns={"distance_km": "km"}))


def direct_service(c: TransitCoefs, sp: pd.DataFrame, d_values=D_VALUES) -> pd.DataFrame:
    """p_k0 at each D: direct legs from seller zip to customer zip, tau = 0."""
    legs = direct_legs(c, sp)
    for d in d_values:
        legs[f"p_{d}"] = prob_within(c, legs["mu"], d - legs["handoff_days"].to_numpy())
    return _weighted_p(legs, ["flow_id"], d_values)


def hub_legs(c: TransitCoefs, sp: pd.DataFrame, routes: pd.DataFrame, hubs: pd.DataFrame,
             lanes: pd.DataFrame, values: Mapping[str, float]) -> pd.DataFrame:
    """One row per (allowed route, service parcel) with the route's extra time tau and the last leg's mu."""
    legs = routes.loc[:, ["flow_id", "hub_id", "origin_state", "km_hd"]].merge(
        hubs.loc[:, ["hub_id", "state", "region_code"]], on="hub_id", how="left")
    legs = legs.merge(lanes.loc[:, ["origin_state", "hub_id", "road_km"]], on=["origin_state", "hub_id"], how="left")
    if legs["state"].isna().any() or legs["road_km"].isna().any():
        raise NetworkInputError("a route has no candidate hub or no lane")
    legs["tau_days"] = hub_tau_days(values, legs["road_km"])
    legs = legs.drop(columns="origin_state").merge(
        sp.loc[:, ["flow_id", "dest_state", "dest_region", "handoff_days", "handoff_imputed", "parcels"]],
        on="flow_id", how="inner")
    return transit_mu(c, legs.assign(km=legs["km_hd"], same_state=legs["state"] == legs["dest_state"],
                                     origin_region=legs["region_code"]))


def hub_service(c: TransitCoefs, sp: pd.DataFrame, routes: pd.DataFrame, hubs: pd.DataFrame,
                lanes: pd.DataFrame, values: Mapping[str, float], d_values=D_VALUES) -> pd.DataFrame:
    """p_kh at each D for every allowed route, with the route's extra time tau."""
    legs = hub_legs(c, sp, routes, hubs, lanes, values)
    for d in d_values:
        legs[f"p_{d}"] = prob_within(c, legs["mu"], d - legs["handoff_days"].to_numpy() - legs["tau_days"].to_numpy())
    out = _weighted_p(legs, ["flow_id", "hub_id"], d_values)
    out = out.merge(legs.groupby(["flow_id", "hub_id"], as_index=False)["tau_days"].first(), on=["flow_id", "hub_id"])
    if len(out) != len(routes):
        raise NetworkInputError("hub service does not cover every allowed route")
    return out


# ---- Piece 7: read the database tables and assemble NetworkInputs (Phase 8 step 13 gate) ----
#
# read_inputs runs one query per input through a reader (db.read_sql in production; a fake in tests)
# and turns PostgreSQL numeric (Decimal) columns into floats. build_inputs is pure: it runs pieces
# 1-6 in order and returns everything the hub model needs, the gate checks and a summary.
# Gate (spec Sec. 21 step 13): the commodities reconcile to mart.od_flow_base_year (C03 identities,
# piece 2) and every commodity has a direct cost and a direct service probability in [0, 1].

INPUT_QUERIES = {
    "flows": "SELECT flow_id, origin_state, dest_cep3, dest_state, dest_region, shipments, actual_kg, "
             "billable_kg, freight_paid FROM mart.od_flow_base_year",
    "parcels": "SELECT origin_state, dest_cep3, dest_state, origin_region, dest_region, n_items, actual_kg, "
               "distance_km, handoff_days FROM mart.shipment_model_frame WHERE is_base_year",
    "forecast_summary": "SELECT series, g_low, g_central, g_high FROM model.forecast_summary WHERE run_id = :forecast_run",
    "hub_candidate": "SELECT hub_id, city, state, region_code, state_kg_share FROM core.hub_candidate",
    "dist_origin_hub": "SELECT origin_state, hub_id, gc_km FROM core.dist_origin_hub",
    "dist_hub_cep3": "SELECT hub_id, cep3, gc_km FROM core.dist_hub_cep3",
    "dist_origin_cep3": "SELECT origin_state, cep3, gc_km FROM core.dist_origin_cep3",
    "origin_gateway": "SELECT origin_state, region_code FROM core.origin_gateway",
    "tariff": "SELECT km_from, km_to, rate_base_year FROM ref.v_linehaul_tariff_base_year",
    "freight_fit": "SELECT weight_col, distance_knots_km, distance_floor_km, design_level_factor "
                   "FROM model.freight_fit WHERE run_id = :freight_run",
    "freight_coef": "SELECT term, estimate FROM model.freight_fit_coef WHERE run_id = :freight_run",
    "freight_range": "SELECT same_state, min_km, max_km FROM model.freight_fit_range WHERE run_id = :freight_run",
    "transit_fit": "SELECT distance_floor_km, min_transit_days, design_shift, n_resid, trend_phi, fit_last_month, "
                   "base_month FROM model.transit_fit WHERE run_id = :transit_run",
    "transit_coef": "SELECT term, estimate FROM model.transit_fit_coef WHERE run_id = :transit_run",
    "transit_range": "SELECT same_state, min_km, max_km FROM model.transit_fit_range WHERE run_id = :transit_run",
    "transit_resid": "SELECT resid FROM model.transit_resid WHERE run_id = :transit_run ORDER BY rank",
}


def _decimals_to_float(df: pd.DataFrame) -> pd.DataFrame:
    """PostgreSQL numeric arrives as Decimal objects; turn those columns into floats."""
    from decimal import Decimal
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            sample = out[col].dropna()
            if len(sample) and isinstance(sample.iloc[0], Decimal):
                out[col] = out[col].astype(float)
    return out


def read_inputs(read, freight_run: int, transit_run: int, forecast_run: int) -> dict[str, pd.DataFrame]:
    """Every table build_inputs needs, read with read(sql, params) (db.read_sql in production)."""
    runs = {"freight_run": int(freight_run), "transit_run": int(transit_run), "forecast_run": int(forecast_run)}
    frames = {}
    for name, query in INPUT_QUERIES.items():
        params = {k: v for k, v in runs.items() if f":{k}" in query}
        frames[name] = _decimals_to_float(read(query, params))
        if frames[name].empty:
            raise NetworkInputError(f"input {name!r} is empty (runs {runs})")
    return frames


@dataclass(frozen=True)
class NetworkInputs:
    commodities: pd.DataFrame       # one row per k: volumes, c_dir, p_<D> direct, flags
    routes: pd.DataFrame            # allowed, in-range (k, h): distances, c_last, p_<D> via hub, tau
    excluded_routes: pd.DataFrame   # allowed by pruning but outside the freight-model range (Sec. 10)
    lanes: pd.DataFrame             # (o, h): km, road km, trip cost T_oh
    hubs: pd.DataFrame              # candidate hubs at the threshold
    costs: DerivedCosts
    settings: dict
    checks: dict[str, bool]
    summary: dict[str, float]

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def build_inputs(frames: Mapping[str, pd.DataFrame], values: Mapping[str, float], rent_brl_m2_month: float,
                 volume: float = 1.0, growth_case: str = "central", threshold_share: float | None = None,
                 l_max_km: float | None = None, rho: float | None = None, d_values=D_VALUES,
                 transit_phi: float | None = None) -> NetworkInputs:
    """Run pieces 1-6 on the input tables; return NetworkInputs with gate checks and a summary.

    transit_phi (CN-83): None uses the stored design shift; a number re-derives it at that trend phi.
    """
    threshold_share = values["network.candidate_threshold_share"] if threshold_share is None else threshold_share
    l_max_km = values["network.l_max_km"] if l_max_km is None else l_max_km
    rho = values["network.rho"] if rho is None else rho
    f = frames
    growth = growth_by_region(f["forecast_summary"], growth_case)
    comm = commodities(f["flows"], growth, volume)
    recon = reconcile_commodities(comm, f["flows"], growth, volume)
    costs = derived_costs(values, rent_brl_m2_month, firstmile_rate(f["tariff"], values))
    hubs = candidate_hubs(f["hub_candidate"], threshold_share)
    routes = allowed_routes(comm, hubs, f["dist_origin_hub"], f["dist_hub_cep3"], f["dist_origin_cep3"], l_max_km, rho)
    origins = f["dist_origin_hub"][f["dist_origin_hub"]["origin_state"].isin(comm["origin_state"])]
    lanes = lane_costs(origins, hubs, f["tariff"], values)

    fc = freight_coefs(f["freight_fit"].iloc[0], f["freight_coef"], f["freight_range"])
    regions = dict(zip(f["origin_gateway"]["origin_state"], f["origin_gateway"]["region_code"]))
    pp = pricing_parcels(f["parcels"], comm, f["dist_origin_cep3"], regions)
    tc = transit_coefs(f["transit_fit"].iloc[0], f["transit_coef"], f["transit_range"], f["transit_resid"]["resid"],
                       design_phi=transit_phi)
    sp = service_parcels(pp)

    p_cols = [f"p_{d}" for d in d_values]
    d_cost = direct_costs(fc, pp, comm)
    d_svc = direct_service(tc, sp, d_values).rename(columns={
        "unseen_region": "unseen_region_transit", "out_of_range": "out_of_range_transit"})
    comm = comm.merge(d_cost, on="flow_id", how="left").merge(d_svc, on="flow_id", how="left")

    r_cost = last_leg_costs(fc, pp, comm, routes, hubs)
    r_svc = hub_service(tc, sp, routes, hubs, lanes, values, d_values)
    allr = (routes.merge(r_cost.drop(columns=["km_hd"]), on=["flow_id", "hub_id"], how="left")
                  .merge(r_svc.rename(columns={"unseen_region": "unseen_region_transit",
                                               "out_of_range": "out_of_range_transit"}),
                         on=["flow_id", "hub_id"], how="left"))
    excluded = allr[allr["out_of_range"]].reset_index(drop=True)
    kept = allr[~allr["out_of_range"]].reset_index(drop=True)

    probs = pd.concat([comm[p_cols], kept[p_cols]])
    checks = {**{f"recon_{k}": bool(v) for k, v in recon.items()},
              "direct_cost_every_commodity": bool(comm["c_dir"].notna().all() and (comm["c_dir"] > 0).all()),
              "direct_service_every_commodity": bool(comm[p_cols].notna().all().all()),
              "route_cost_every_route": bool(kept["c_last"].notna().all() and (kept["c_last"] > 0).all()),
              "probabilities_in_0_1": bool(((probs >= 0) & (probs <= 1)).all().all()),
              "probabilities_rise_with_d": bool((probs.diff(axis=1).iloc[:, 1:] >= -1e-12).all().all()),
              "lane_for_every_route": bool(kept.merge(lanes, on=["origin_state", "hub_id"]).shape[0] == len(kept))}
    m0 = float(comm["c_dir"].sum())
    observed = float(comm["base_freight_paid"].sum())
    reach = comm["flow_id"].isin(kept["flow_id"])
    summary = {
        "commodities": float(len(comm)), "design_shipments": float(comm["n"].sum()),
        "design_billable_kg": float(comm["w"].sum()), "candidate_hubs": float(len(hubs)),
        "routes_allowed": float(len(allr)), "routes_excluded_range": float(len(excluded)),
        "routes_kept": float(len(kept)), "commodities_with_hub_option": float(reach.sum()),
        "share_shipments_with_hub_option": float(comm.loc[reach, "n"].sum() / comm["n"].sum()),
        "lanes": float(len(lanes)), "fallback_commodities": float(comm["fallback"].sum()),
        "handoff_imputed_commodities": float(comm["handoff_imputed"].sum()),
        "unseen_region_direct_parcels": float(comm["unseen_region_parcels"].sum()),
        "routes_unseen_region": float(kept["unseen_region"].sum()),
        "m0_cost": m0, "observed_base_freight": observed, "m0_vs_observed": m0 / observed,
        **{f"m0_service_{d}": float((comm["n"] * comm[f"p_{d}"]).sum() / comm["n"].sum()) for d in d_values},
    }
    settings = {"volume": float(volume), "growth_case": growth_case, "threshold_share": float(threshold_share),
                "l_max_km": float(l_max_km), "rho": float(rho), "d_values": tuple(d_values)}
    return NetworkInputs(comm, kept, excluded, lanes, hubs, costs, settings, checks, summary)


# ---- Piece 8: rows for the model tables (CN-75); written by model_store.save_network_inputs ----

STORED_D = (5, 7, 10, 14, 21)        # the p_<D> columns of model.route_option


def storage_rows(ni: NetworkInputs, runs: Mapping[str, int], rent_brl_m2_month: float) -> dict[str, list[dict]]:
    """Rows for model.network_input, network_hub, network_lane, network_commodity and route_option."""
    if tuple(ni.settings["d_values"]) != STORED_D:
        raise NetworkInputError(f"route_option stores D = {STORED_D}, got {ni.settings['d_values']}")
    p_cols = [f"p_{d}" for d in STORED_D]
    s, c = ni.summary, ni.costs
    failed = [name for name, ok in ni.checks.items() if not ok]
    header = {
        "freight_run_id": int(runs["fit-freight"]), "transit_run_id": int(runs["fit-transit"]),
        "forecast_run_id": int(runs["forecast"]), "volume": ni.settings["volume"],
        "growth_case": ni.settings["growth_case"], "threshold_share": ni.settings["threshold_share"],
        "l_max_km": ni.settings["l_max_km"], "rho": ni.settings["rho"], "rent_brl_m2_month": float(rent_brl_m2_month),
        "truck_payload_kg": c.truck_payload_kg, "load_factor": c.load_factor, "min_trips_per_year": c.min_trips_per_year,
        "handling_per_parcel": c.handling_per_parcel, "first_mile_per_parcel": c.first_mile_per_parcel,
        "n_commodities": int(s["commodities"]), "n_hubs": int(s["candidate_hubs"]), "n_routes": int(s["routes_kept"]),
        "n_routes_excluded": int(s["routes_excluded_range"]), "design_shipments": s["design_shipments"],
        "design_billable_kg": s["design_billable_kg"], "m0_cost": s["m0_cost"],
        "observed_base_freight": s["observed_base_freight"], "n_checks": len(ni.checks),
        "failed_checks": ", ".join(failed) if failed else None}
    hubs = [{"hub_id": h["hub_id"], "size": size.size, "city": h["city"], "state": h["state"],
             "region_code": h["region_code"], "state_kg_share": h["state_kg_share"], "area_m2": size.area_m2,
             "fixed_cost": size.fixed_cost, "capacity_parcels": size.capacity_parcels}
            for h in ni.hubs.to_dict("records") for size in c.hubs]
    lanes = ni.lanes.loc[:, ["origin_state", "hub_id", "gc_km", "road_km", "trip_cost"]].to_dict("records")
    comm_cols = ["flow_id", "origin_state", "dest_cep3", "dest_state", "dest_region", "g", "base_shipments",
                 "base_billable_kg", "base_actual_kg", "base_freight_paid", "n", "w", "actual_kg", "fallback",
                 "handoff_imputed", "unseen_region_parcels"]
    comm = ni.commodities.loc[:, comm_cols].to_dict("records")
    k = ni.commodities
    direct = pd.DataFrame({
        "flow_id": k["flow_id"], "route": "direct", "hub_id": None, "parcel_cost": k["c_dir"],
        "km_oh": None, "km_hd": None, "km_od": None, "tau_days": 0.0, **{p: k[p] for p in p_cols},
        "in_range": True, "unseen_region": (k["unseen_region_parcels"] > 0) | k["unseen_region_transit"]})
    hub_routes = pd.concat([ni.routes, ni.excluded_routes], ignore_index=True)
    via = pd.DataFrame({
        "flow_id": hub_routes["flow_id"], "route": hub_routes["hub_id"], "hub_id": hub_routes["hub_id"],
        "parcel_cost": hub_routes["c_last"], "km_oh": hub_routes["km_oh"], "km_hd": hub_routes["km_hd"],
        "km_od": hub_routes["km_od"], "tau_days": hub_routes["tau_days"], **{p: hub_routes[p] for p in p_cols},
        "in_range": ~hub_routes["out_of_range"].astype(bool),
        "unseen_region": hub_routes["unseen_region"].astype(bool) | hub_routes["unseen_region_transit"].astype(bool)})
    routes = [r for part in (direct, via) for r in part.astype(object).where(part.notna(), None).to_dict("records")]
    return {"network_input": [header], "network_hub": hubs, "network_lane": lanes,
            "network_commodity": comm, "route_option": routes}
