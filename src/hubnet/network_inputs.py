"""Network-model inputs (spec Sec. 12-13; Phase 8 step 13; docs/model_formulation.md).

Builds every number the hub model needs. Piece 1 (this file so far): derived costs.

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

from hubnet.params import Param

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
