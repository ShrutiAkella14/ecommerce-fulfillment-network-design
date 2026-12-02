"""Post-solve identity checks (spec Sec. 12, "Identity checks"; docs/model_formulation.md Sec. 9).

Every Optimal or Feasible solve is audited against the data: cost parts are recomputed from the
returned flows, never read from the solver, so a wrong objective, a missing truck or flow through a
closed hub cannot pass silently. check_solution raises SolutionCheckError on any failure.
"""
from __future__ import annotations

import pandas as pd

from hubnet.optimize.models import ModelData, SolverSettings, evaluate_status_quo, solve_hub_network
from hubnet.optimize.results import SolveResult


class SolutionCheckError(RuntimeError):
    """A solve result that does not satisfy the model's identities."""


def _close(a: float, b: float, rel: float) -> bool:
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


def recomputed_costs(data: ModelData, result: SolveResult) -> dict[str, float]:
    """The five cost parts recomputed from the data and the result's flows, trips and hubs."""
    f = result.flows
    direct = f[f["route"] == "direct"].merge(data.commodities.loc[:, ["flow_id", "c_dir"]], on="flow_id")
    via = f[f["route"] != "direct"].rename(columns={"route": "hub_id"}).merge(
        data.route_frame().loc[:, ["flow_id", "hub_id", "c_last", "n"]], on=["flow_id", "hub_id"])
    lanes = result.lanes.merge(data.lanes, on=["origin_state", "hub_id"], how="left")
    fixed = result.hubs.merge(data.hubs, on=["hub_id", "size"], how="left")
    return {"direct": float((direct["c_dir"] * direct["share"]).sum()),
            "last_leg": float((via["c_last"] * via["share"]).sum()),
            "first_mile_handling": float((data.parcel_cost * via["n"] * via["share"]).sum()),
            "linehaul": float((lanes["trip_cost"] * lanes["trips"]).sum()),
            "fixed": float(fixed["fixed_cost"].sum())}


def solution_checks(data: ModelData, result: SolveResult, tol: float = 1e-6) -> dict[str, bool]:
    """Identity checks 1-6 for one solve; True means the identity holds."""
    if not result.has_solution:
        raise SolutionCheckError(f"{result.status} results carry no solution to check")
    costs = recomputed_costs(data, result)
    f = result.flows
    via = f[f["route"] != "direct"].rename(columns={"route": "hub_id"}).merge(
        data.route_frame(), on=["flow_id", "hub_id"])
    opened = set(result.hubs["hub_id"])
    through = via.assign(p=via["n"] * via["share"]).groupby("hub_id")["p"].sum()
    cap = result.hubs.merge(data.hubs, on=["hub_id", "size"]).set_index("hub_id")["capacity_parcels"]
    lane_kg = via.assign(kg=via["w"] * via["share"]).groupby(["origin_state", "hub_id"])["kg"].sum()
    lanes = result.lanes.set_index(["origin_state", "hub_id"])
    kg = lane_kg.reindex(lanes.index).fillna(0.0)
    used = via[via["share"] > tol]
    active = set(lanes.index[lanes["active"]])
    adoption = result.settings.get("adoption", 1.0)
    checks = {
        "1_objective_equals_cost_parts": _close(result.objective, sum(costs.values()), tol)
            and all(_close(result.costs[p], costs[p], tol) for p in costs),
        "2_shares_sum_to_one": bool((f.groupby("flow_id")["share"].sum() - 1).abs().max() <= tol)
            and set(f["flow_id"]) == set(data.commodities["flow_id"]),
        "2_adoption_respected": bool(via.groupby("flow_id")["share"].sum().max() <= adoption + tol) if len(via) else True,
        "3_no_flow_via_closed_hub": set(used["hub_id"]) <= opened,
        "3_capacity_respected": all(through.get(h, 0.0) <= cap[h] * (1 + tol) + tol for h in opened),
        "3_no_flow_on_inactive_lane": set(zip(used["origin_state"], used["hub_id"])) <= active,
        "4_trips_carry_the_kg": bool((data.kg_per_trip * lanes["trips"] >= kg * (1 - tol) - tol).all()),
        "4_min_trips_on_active_lanes": bool((lanes.loc[lanes["active"], "trips"] >= data.min_trips * (1 - tol)).all()),
        "5_binaries_integral": result.max_binary_deviation is not None and result.max_binary_deviation <= tol,
    }
    floor = result.settings.get("service_floor")
    if floor is not None:
        d, alpha = floor
        checks["6_service_floor"] = result.service[d] >= alpha - tol
    return checks


def check_solution(data: ModelData, result: SolveResult, tol: float = 1e-6) -> dict[str, bool]:
    """Run solution_checks; raise SolutionCheckError naming every failed identity."""
    checks = solution_checks(data, result, tol)
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise SolutionCheckError(f"{result.model} failed identity check(s): {', '.join(failed)}")
    return checks


def check_m0_identity(data: ModelData, settings: SolverSettings = SolverSettings(), tol: float = 1e-6) -> bool:
    """Identity 7: M1 with every hub forced closed costs exactly M0."""
    closed = solve_hub_network(data, forced_closed=tuple(sorted(set(data.hubs["hub_id"]))), settings=settings)
    m0 = evaluate_status_quo(data)
    if not closed.is_optimal or not _close(closed.objective, m0.objective, tol):
        raise SolutionCheckError(f"M1 with all hubs closed ({closed.status}, {closed.objective}) differs from M0 ({m0.objective})")
    return True
