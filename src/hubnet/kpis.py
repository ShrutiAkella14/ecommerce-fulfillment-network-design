"""Scenario and sweep KPIs from one solve (spec Sec. 16: K21-K28; CN-78 defers K29-K30).

Every KPI is computed from the solve result and the model data that solve used, never from re-read
files, so each scenario uses its own demand and costs. A result without a solution (Infeasible,
NotSolved, Error) gets no cost, KPI or hub value: the metric fields are None and the child tables are
empty, matching the database status rule (sql/70_model, Phase 9).
"""
from __future__ import annotations

import pandas as pd

from hubnet.optimize.models import ModelData
from hubnet.optimize.results import COST_PARTS, SolveResult

STORED_D = (5, 7, 10, 14, 21)                            # service_<D> columns of the scenario tables
COST_COLUMNS = tuple(f"{p}_cost" for p in COST_PARTS)    # direct_cost ... fixed_cost
SUMMARY_METRICS = ("total_cost", *COST_COLUMNS, "cost_per_shipment", "cost_per_kg", "n_hubs_s", "n_hubs_l",
                   "hub_vector", "hub_share_shipments", "hub_share_kg", *(f"service_{d}" for d in STORED_D))
POINT_METRICS = tuple(c for c in SUMMARY_METRICS if c not in ("cost_per_shipment", "cost_per_kg"))
ZERO_TOL = 1e-6          # solver noise: |x| below this is 0 (costs) and shares at or below 1e-9 are unused


def _nonneg(x: float) -> float:
    """Solver values a hair below zero (e.g. -1e-12) are zero; a real negative cost is an error."""
    x = float(x)
    if x < -ZERO_TOL:
        raise ValueError(f"negative cost {x}")
    return max(x, 0.0)


def _share(x: float) -> float:
    return min(max(float(x), 0.0), 1.0)


def hub_vector(hubs: pd.DataFrame | None) -> str:
    """Opened hubs as sorted 'hub:size' pairs, '' when none: the decision a switch point compares."""
    if hubs is None or hubs.empty:
        return ""
    return ",".join(sorted(f"{h}:{s}" for h, s in zip(hubs["hub_id"], hubs["size"])))


def status_fields(result: SolveResult) -> dict:
    """Status columns of a scenario or sweep row. The MIP gap comes from HiGHS (CN-80); CBC via PuLP gives none."""
    return {"status": result.status, "sol_status": result.sol_status, "mip_gap": result.settings.get("mip_gap"),
            "solve_seconds": result.seconds}


def _via(data: ModelData, result: SolveResult) -> pd.DataFrame:
    f = result.flows
    return f[f["route"] != "direct"].rename(columns={"route": "hub_id"}).merge(
        data.route_frame().loc[:, ["flow_id", "hub_id", "origin_state", "n", "w"]], on=["flow_id", "hub_id"])


def compute_kpis(data: ModelData, result: SolveResult) -> dict:
    """K21-K25 and K28 for one solve; every metric is None when the result has no solution.

    total_cost is the sum of the five cost parts (identity 1 holds it equal to the objective).
    """
    k = data.commodities
    out = {"shipments": float(k["n"].sum()), "billable_kg": float(k["w"].sum())}
    if not result.has_solution:
        return {**out, **{c: None for c in SUMMARY_METRICS}}
    parts = {f"{p}_cost": _nonneg(result.costs[p]) for p in COST_PARTS}
    total = sum(parts.values())
    via = _via(data, result)
    sizes = list(result.hubs["size"])
    out.update({
        "total_cost": total, **parts,
        "cost_per_shipment": total / out["shipments"], "cost_per_kg": total / out["billable_kg"],
        "n_hubs_s": sizes.count("S"), "n_hubs_l": sizes.count("L"), "hub_vector": hub_vector(result.hubs),
        "hub_share_shipments": _share((via["n"] * via["share"]).sum() / out["shipments"]),
        "hub_share_kg": _share((via["w"] * via["share"]).sum() / out["billable_kg"]),
        **{f"service_{d}": (_share(result.service[d]) if d in result.service else None) for d in STORED_D},
    })
    return out


def hub_table(data: ModelData, result: SolveResult) -> list[dict]:
    """K24 and K26: one row per opened hub with throughput and utilization."""
    if not result.has_solution or result.hubs.empty:
        return []
    via = _via(data, result)
    through = via.assign(p=via["n"] * via["share"], kg=via["w"] * via["share"]).groupby("hub_id")[["p", "kg"]].sum()
    rows = []
    for r in result.hubs.merge(data.hubs, on=["hub_id", "size"]).itertuples(index=False):
        p = float(through["p"].get(r.hub_id, 0.0))
        rows.append({"hub_id": r.hub_id, "size": r.size, "fixed_cost": float(r.fixed_cost),
                     "capacity_parcels": float(r.capacity_parcels), "throughput_parcels": p,
                     "throughput_kg": float(through["kg"].get(r.hub_id, 0.0)),
                     "utilization": p / float(r.capacity_parcels)})
    return sorted(rows, key=lambda r: r["hub_id"])


def flow_table(data: ModelData, result: SolveResult, tol: float = 1e-9) -> list[dict]:
    """K25: every route a commodity uses (share > tol) with its shipments, kg and parcel-leg cost.

    parcel_cost is C_dir x share for direct, (C_last + (c_fm + c_hd) x n) x share via a hub; adding the
    lane and hub fixed costs gives the total cost.
    """
    if not result.has_solution:
        return []
    k = data.commodities.set_index("flow_id")
    c_last = dict(zip(zip(data.routes["flow_id"], data.routes["hub_id"]), data.routes["c_last"]))
    f = result.flows[result.flows["share"] > tol]
    rows = []
    for fl, route, raw in zip(f["flow_id"], f["route"], f["share"]):
        share, n, w = _share(raw), float(k.at[fl, "n"]), float(k.at[fl, "w"])
        if route == "direct":
            cost, hub = float(k.at[fl, "c_dir"]) * share, None
        else:
            cost, hub = (float(c_last[(fl, route)]) + data.parcel_cost * n) * share, route
        rows.append({"flow_id": fl, "route": route, "hub_id": hub, "share": share, "shipments": n * share,
                     "billable_kg": w * share, "parcel_cost": cost})
    return rows


def linehaul_table(data: ModelData, result: SolveResult, payload_kg: float, tol: float = 1e-9) -> list[dict]:
    """K27: one row per lane with trips > tol; truck fill = kg / (trips x Q), Q = truck payload in kg."""
    if not result.has_solution:
        return []
    via = _via(data, result)
    kg = via.assign(kg=via["w"] * via["share"]).groupby(["origin_state", "hub_id"])["kg"].sum()
    trip = dict(zip(zip(data.lanes["origin_state"], data.lanes["hub_id"]), data.lanes["trip_cost"]))
    rows = []
    for o, h, t in zip(result.lanes["origin_state"], result.lanes["hub_id"], result.lanes["trips"]):
        if t <= tol:
            continue
        lane_kg = float(kg.get((o, h), 0.0))
        rows.append({"origin_state": o, "hub_id": h, "trips": float(t), "billable_kg": lane_kg,
                     "truck_fill": lane_kg / (float(t) * payload_kg), "trip_cost": float(trip[(o, h)]),
                     "lane_cost": float(trip[(o, h)]) * float(t)})
    return sorted(rows, key=lambda r: (r["origin_state"], r["hub_id"]))


def check_table(checks: dict[str, bool], case_kind: str, case_id: str, detail: str | None = None) -> list[dict]:
    """Rows for model.solution_check: one per identity or robustness check of one case."""
    return [{"case_kind": case_kind, "case_id": case_id, "check_name": name, "passed": bool(ok), "detail": detail}
            for name, ok in checks.items()]
