"""Hub-network models M0, M1 and M2 (spec Sec. 12; docs/model_formulation.md).

M0 evaluates today's network (everything direct) without a solver. M1 is the hub-location MILP:
objective and constraints C1-C9 of the formulation document, with seller adoption and forced
closures. M2 is M1 plus the service floor C10. One builder serves M1 and M2, so the two cannot drift.

Units (CN-38, CN-72, CN-76): n_k parcels/yr; w_k billable kg/yr (trucks); first mile + handling
charged per parcel; hub capacity K_s in parcels/yr; trip cost T_oh per truck trip.
"""
from __future__ import annotations

import math
import subprocess
import time
from dataclasses import dataclass, field, replace

import pandas as pd
import pulp
from pulp.apis import coin_api

from hubnet.optimize.results import SolveResult

COMMODITY_COLUMNS = ("flow_id", "origin_state", "n", "w", "c_dir")
ROUTE_COLUMNS = ("flow_id", "hub_id", "c_last")
LANE_COLUMNS = ("origin_state", "hub_id", "trip_cost")
HUB_COLUMNS = ("hub_id", "size", "fixed_cost", "capacity_parcels")
SCALE_TARGETS = ("hub_fixed_cost", "trip_cost", "parcel_freight", "parcel_cost")   # ModelData.scaled levers


class ModelDataError(ValueError):
    """Model data that is incomplete or inconsistent."""


class _SubprocessShim:
    """The subprocess module with Popen replaced (used only while one CBC call runs)."""

    def __init__(self, popen):
        self.Popen = popen

    def __getattr__(self, name):
        return getattr(subprocess, name)


class TimedCBC(pulp.PULP_CBC_CMD):
    """PuLP's bundled CBC with a wall-clock stop (Phase 9, step 17e).

    CBC checks its own -sec limit only in some phases: on the S08 service-floor model it ran far past
    the limit inside its root heuristics. If CBC is still running wall_limit_s after it started, it is
    stopped and the solve is reported NotSolved (stopped = True), never as a cost.
    """

    def __init__(self, *args, wall_limit_s: float | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.wall_limit_s = wall_limit_s
        self.stopped = False

    def solve_CBC(self, lp, use_mps=True):
        if self.wall_limit_s is None or not hasattr(coin_api, "subprocess"):
            return super().solve_CBC(lp, use_mps)
        owner = self

        class Popen(subprocess.Popen):
            def wait(self, timeout=None):
                if timeout is not None:
                    return super().wait(timeout)
                try:
                    return super().wait(owner.wall_limit_s)
                except subprocess.TimeoutExpired:
                    owner.stopped = True
                    self.kill()
                    return super().wait()

        saved = coin_api.subprocess
        coin_api.subprocess = _SubprocessShim(Popen)
        try:
            return super().solve_CBC(lp, use_mps)
        finally:
            coin_api.subprocess = saved


@dataclass(frozen=True)
class SolverSettings:
    """D10 / CN-80: one thread, relative gap 1e-4, time limit 600 s, fixed seed; HiGHS by default.

    name 'highs' (CN-80) or 'cbc' (the original D10 solver, kept as a cross-check). For CBC only:
    hard_stop_grace_s is the wall-clock time it may run past its own limit before it is stopped (step 17e).
    """
    time_limit_s: float = 600.0
    gap_rel: float = 1e-4
    threads: int = 1
    seed: int = 42
    hard_stop_grace_s: float = 60.0
    name: str = "highs"

    def solver(self, warm_start: bool = False) -> pulp.LpSolver:
        if self.name == "highs":
            return pulp.HiGHS(msg=False, timeLimit=self.time_limit_s, gapRel=self.gap_rel, threads=self.threads,
                              random_seed=self.seed)
        if self.name == "cbc":
            return TimedCBC(msg=False, threads=self.threads, gapRel=self.gap_rel, timeLimit=self.time_limit_s,
                            options=[f"randomCbcSeed {self.seed}"], warmStart=warm_start,
                            wall_limit_s=self.time_limit_s + self.hard_stop_grace_s)
        raise ModelDataError(f"unknown solver {self.name!r}; expected 'highs' or 'cbc'")


@dataclass(frozen=True)
class ModelData:
    commodities: pd.DataFrame     # flow_id, origin_state, n, w, c_dir, p_<D> (direct)
    routes: pd.DataFrame          # flow_id, hub_id, c_last, p_<D> (via hub); in-range options only
    lanes: pd.DataFrame           # origin_state, hub_id, trip_cost
    hubs: pd.DataFrame            # hub_id, size, fixed_cost, capacity_parcels
    parcel_cost: float            # c_fm + c_hd, BRL/parcel (CN-72)
    kg_per_trip: float            # Q x LF, billable kg
    min_trips: float              # F_min, trips/yr on an active lane
    d_values: tuple[int, ...] = field(default=())

    def __post_init__(self):
        for name, frame, cols in (("commodities", self.commodities, COMMODITY_COLUMNS),
                                  ("routes", self.routes, ROUTE_COLUMNS),
                                  ("lanes", self.lanes, LANE_COLUMNS), ("hubs", self.hubs, HUB_COLUMNS)):
            missing = [c for c in cols if c not in frame.columns]
            if missing:
                raise ModelDataError(f"{name} lack columns: {', '.join(missing)}")
        if self.commodities["flow_id"].duplicated().any():
            raise ModelDataError("commodities repeat a flow_id")
        if self.routes.duplicated(["flow_id", "hub_id"]).any() or self.hubs.duplicated(["hub_id", "size"]).any():
            raise ModelDataError("routes or hubs repeat a key")
        if not set(self.routes["flow_id"]) <= set(self.commodities["flow_id"]):
            raise ModelDataError("a route points to an unknown commodity")
        if not set(self.routes["hub_id"]) <= set(self.hubs["hub_id"]):
            raise ModelDataError("a route points to an unknown hub")
        lanes_needed = set(zip(self.route_frame()["origin_state"], self.route_frame()["hub_id"]))
        if not lanes_needed <= set(zip(self.lanes["origin_state"], self.lanes["hub_id"])):
            raise ModelDataError("a route has no linehaul lane")
        for d in self.d_values:
            if f"p_{d}" not in self.commodities.columns or f"p_{d}" not in self.routes.columns:
                raise ModelDataError(f"service probabilities p_{d} are missing")
        if min(self.parcel_cost, self.kg_per_trip, self.min_trips) <= 0:
            raise ModelDataError("parcel_cost, kg_per_trip and min_trips must be > 0")

    def route_frame(self) -> pd.DataFrame:
        """Routes with each commodity's origin, n and w attached."""
        return self.routes.merge(self.commodities.loc[:, ["flow_id", "origin_state", "n", "w"]], on="flow_id")

    @classmethod
    def from_network_inputs(cls, ni) -> "ModelData":
        """ModelData from a network_inputs.NetworkInputs (step 13): in-range routes only, hubs x sizes."""
        p_cols = [f"p_{d}" for d in ni.settings["d_values"]]
        hubs = pd.DataFrame([{"hub_id": h, "size": s.size, "fixed_cost": s.fixed_cost,
                              "capacity_parcels": s.capacity_parcels}
                             for h in ni.hubs["hub_id"] for s in ni.costs.hubs])
        return cls(commodities=ni.commodities.loc[:, ["flow_id", "origin_state", "n", "w", "c_dir", *p_cols]],
                   routes=ni.routes.loc[:, ["flow_id", "hub_id", "c_last", *p_cols]],
                   lanes=ni.lanes.loc[:, ["origin_state", "hub_id", "trip_cost"]],
                   hubs=hubs, parcel_cost=ni.costs.parcel_cost, kg_per_trip=ni.costs.kg_per_trip,
                   min_trips=ni.costs.min_trips_per_year, d_values=tuple(ni.settings["d_values"]))

    def scaled(self, target: str, multiplier: float) -> "ModelData":
        """A copy with one cost lever multiplied (spec Sec. 14-15: S04, S05, SW2, SW3, SW5, SW7).

        hub_fixed_cost scales F_s; trip_cost scales T_oh; parcel_freight scales C_dir and C_last together;
        parcel_cost scales c_fm + c_hd per parcel. The original data is not changed.
        """
        m = float(multiplier)
        if not m > 0:
            raise ModelDataError(f"multiplier must be > 0, got {multiplier!r}")
        if target == "hub_fixed_cost":
            return replace(self, hubs=self.hubs.assign(fixed_cost=self.hubs["fixed_cost"] * m))
        if target == "trip_cost":
            return replace(self, lanes=self.lanes.assign(trip_cost=self.lanes["trip_cost"] * m))
        if target == "parcel_freight":
            return replace(self, commodities=self.commodities.assign(c_dir=self.commodities["c_dir"] * m),
                           routes=self.routes.assign(c_last=self.routes["c_last"] * m))
        if target == "parcel_cost":
            return replace(self, parcel_cost=self.parcel_cost * m)
        raise ModelDataError(f"unknown scale target {target!r}; expected one of {SCALE_TARGETS}")


def _service(data: ModelData, direct_share: pd.Series, hub_share: pd.Series) -> dict[int, float]:
    """Share of shipments within D days for given route shares (K28)."""
    k = data.commodities.set_index("flow_id")
    r = data.route_frame().set_index(["flow_id", "hub_id"])
    out = {}
    for d in data.d_values:
        on_time = (k["n"] * k[f"p_{d}"] * direct_share.reindex(k.index).fillna(0)).sum()
        if len(r):
            on_time += (r["n"] * r[f"p_{d}"] * hub_share.reindex(r.index).fillna(0)).sum()
        out[d] = float(on_time / k["n"].sum())
    return out


def evaluate_status_quo(data: ModelData) -> SolveResult:
    """M0: every commodity direct. No solver; always Optimal by construction."""
    k = data.commodities
    costs = {"direct": float(k["c_dir"].sum()), "last_leg": 0.0, "first_mile_handling": 0.0,
             "linehaul": 0.0, "fixed": 0.0}
    flows = pd.DataFrame({"flow_id": k["flow_id"], "route": "direct", "share": 1.0})
    return SolveResult(model="M0", status="Optimal", sol_status=1, objective=sum(costs.values()), costs=costs,
                       service=_service(data, pd.Series(1.0, index=k["flow_id"]), pd.Series(dtype=float)),
                       flows=flows, hubs=pd.DataFrame(columns=["hub_id", "size"]),
                       lanes=pd.DataFrame(columns=["origin_state", "hub_id", "trips", "active"]), seconds=0.0,
                       max_binary_deviation=0.0)


def fastest_plan(data: ModelData, d: int, adoption: float = 1.0, forced_closed: tuple[str, ...] = (),
                 fixed_design: tuple[tuple[str, str], ...] | None = None) -> dict | None:
    """A feasible M1/M2 plan that maximises the share within D days (step 17e: the M2 warm start).

    Each commodity takes the open-able route with the highest p_D (direct on ties), sending the adoption
    share via that hub; each used hub gets its cheapest size whose capacity holds the throughput (the fixed
    size under fixed_design, where every listed hub is open); each used lane gets max(F_min, kg / kg per
    trip) trips. Returns None if a hub's throughput exceeds every size it may take.
    """
    k = data.commodities.set_index("flow_id")
    hubs = data.hubs
    if fixed_design is not None:
        allowed = {h: [s] for h, s in fixed_design}
    else:
        allowed = {h: list(g["size"]) for h, g in hubs.groupby("hub_id") if h not in set(forced_closed)}
    r = data.route_frame()
    r = r[r["hub_id"].isin(list(allowed))]
    best = r.sort_values([f"p_{d}", "hub_id"], ascending=[False, True]).drop_duplicates("flow_id")
    best = best[best[f"p_{d}"].to_numpy() > k.loc[best["flow_id"], f"p_{d}"].to_numpy() + 1e-12]
    share = float(adoption)
    hub_share = pd.Series(share, index=pd.MultiIndex.from_arrays([best["flow_id"], best["hub_id"]],
                                                                  names=["flow_id", "hub_id"]), dtype=float)
    direct = pd.Series(1.0, index=k.index)
    direct.loc[best["flow_id"]] = 1.0 - share
    through = (best["n"] * share).groupby(best["hub_id"]).sum()
    cap = dict(zip(zip(hubs["hub_id"], hubs["size"]), hubs["capacity_parcels"]))
    fixed = dict(zip(zip(hubs["hub_id"], hubs["size"]), hubs["fixed_cost"]))
    opened = {}
    for h in sorted(set(through.index) | ({h for h, _ in fixed_design} if fixed_design is not None else set())):
        need = float(through.get(h, 0.0))
        fits = [s for s in allowed[h] if cap[(h, s)] >= need * (1 + 1e-9)]
        if not fits:
            return None
        opened[h] = min(fits, key=lambda s: (fixed[(h, s)], s))
    kg = (best["w"] * share).groupby([best["origin_state"], best["hub_id"]]).sum()
    lanes = {(o, h): max(data.min_trips, float(w) / data.kg_per_trip) for (o, h), w in kg.items() if w > 0}
    return {"direct": direct, "hub": hub_share, "hubs": opened, "lanes": lanes,
            "service": _service(data, direct, hub_share)[d]}


def _status(problem: pulp.LpProblem) -> str:
    if problem.sol_status == 1:
        return "Optimal"
    if problem.sol_status == 2:
        return "Feasible"
    if problem.status == -1 or problem.sol_status == -1:
        return "Infeasible"
    if problem.status == 0 or problem.sol_status == 0:
        return "NotSolved"
    return "Error"


def solve_hub_network(data: ModelData, adoption: float = 1.0, forced_closed: tuple[str, ...] = (),
                      service_floor: tuple[int, float] | None = None,
                      settings: SolverSettings = SolverSettings(),
                      fixed_design: tuple[tuple[str, str], ...] | None = None) -> SolveResult:
    """M1 (service_floor None) or M2 (service_floor = (D, alpha)): build, solve, read back.

    fixed_design fixes every y_hs (spec Sec. 12, forced scenarios): the listed (hub, size) pairs are open,
    every other hub is closed, and only flows and trips are re-optimised (S06: the S01 design minus the
    busiest hub).
    """
    if not 0 <= adoption <= 1:
        raise ModelDataError(f"adoption must be in [0, 1], got {adoption}")
    model = "M1" if service_floor is None else "M2"
    k = data.commodities.set_index("flow_id")
    r = data.route_frame()
    hubs = data.hubs
    lanes = data.lanes.merge(r.loc[:, ["origin_state", "hub_id"]].drop_duplicates(), on=["origin_state", "hub_id"])
    unknown = set(forced_closed) - set(hubs["hub_id"])
    if unknown:
        raise ModelDataError(f"forced closure of unknown hubs: {', '.join(sorted(unknown))}")
    if fixed_design is not None:
        fixed_design = tuple(sorted({(str(h), str(s)) for h, s in fixed_design}))
        known = set(zip(hubs["hub_id"], hubs["size"]))
        bad = [f"{h}:{s}" for h, s in fixed_design if (h, s) not in known]
        if bad:
            raise ModelDataError(f"fixed design names unknown hub sizes: {', '.join(bad)}")
        if len({h for h, _ in fixed_design}) != len(fixed_design):
            raise ModelDataError("fixed design opens a hub at two sizes")
        clash = {h for h, _ in fixed_design} & set(forced_closed)
        if clash:
            raise ModelDataError(f"hubs both forced closed and fixed open: {', '.join(sorted(clash))}")

    prob = pulp.LpProblem(model, pulp.LpMinimize)
    x0 = {f: pulp.LpVariable(f"x0_{i}", lowBound=0, upBound=1) for i, f in enumerate(k.index)}
    xh = {(f, h): pulp.LpVariable(f"xh_{i}", lowBound=0, upBound=1) for i, (f, h) in enumerate(zip(r["flow_id"], r["hub_id"]))}
    y = {(h, s): pulp.LpVariable(f"y_{i}", cat="Binary") for i, (h, s) in enumerate(zip(hubs["hub_id"], hubs["size"]))}
    v = {(o, h): pulp.LpVariable(f"v_{i}", cat="Binary") for i, (o, h) in enumerate(zip(lanes["origin_state"], lanes["hub_id"]))}
    t = {(o, h): pulp.LpVariable(f"t_{i}", lowBound=0) for i, (o, h) in enumerate(zip(lanes["origin_state"], lanes["hub_id"]))}

    keys = list(zip(r["flow_id"], r["hub_id"]))
    n_of = dict(zip(keys, r["n"]))
    w_of = dict(zip(keys, r["w"]))
    c_last_of = dict(zip(keys, r["c_last"]))
    by_hub, by_lane, by_flow = {}, {}, {}
    for key, o in zip(keys, r["origin_state"]):
        by_hub.setdefault(key[1], []).append(key)
        by_lane.setdefault((o, key[1]), []).append(key)
        by_flow.setdefault(key[0], []).append(key)
    fixed = dict(zip(zip(hubs["hub_id"], hubs["size"]), hubs["fixed_cost"]))
    cap = dict(zip(zip(hubs["hub_id"], hubs["size"]), hubs["capacity_parcels"]))
    trip = dict(zip(zip(lanes["origin_state"], lanes["hub_id"]), lanes["trip_cost"]))
    prob += (pulp.lpSum(k.loc[f, "c_dir"] * x0[f] for f in x0)
             + pulp.lpSum((c_last_of[key] + data.parcel_cost * n_of[key]) * xh[key] for key in xh)
             + pulp.lpSum(trip[key] * t[key] for key in t) + pulp.lpSum(fixed[key] * y[key] for key in y))

    for i, f in enumerate(k.index):                                         # C1 routed, C2 adoption
        mine = by_flow.get(f, [])
        prob += x0[f] + pulp.lpSum(xh[key] for key in mine) == 1, f"C1_{i}"
        if mine:
            prob += pulp.lpSum(xh[key] for key in mine) <= adoption, f"C2_{i}"
    sizes_of = hubs.groupby("hub_id")["size"].apply(list).to_dict()
    open_h = {h: pulp.lpSum(y[(h, s)] for s in sizes_of[h]) for h in sizes_of}
    for h in sizes_of:                                                      # C3 one size, C4 capacity
        prob += open_h[h] <= 1, f"C3_{h}"
        prob += (pulp.lpSum(n_of[key] * xh[key] for key in by_hub.get(h, []))
                 <= pulp.lpSum(cap[(h, s)] * y[(h, s)] for s in sizes_of[h])), f"C4_{h}"
        if h in forced_closed:
            prob += open_h[h] == 0, f"closed_{h}"
    if fixed_design is not None:                                            # forced scenarios: every y fixed
        for i, key in enumerate(y):
            prob += y[key] == (1 if key in fixed_design else 0), f"fixed_{i}"
    for i, key in enumerate(keys):                                          # C5 valid inequality
        prob += xh[key] <= open_h[key[1]], f"C5_{i}"
    kg_from = data.commodities.groupby("origin_state")["w"].sum().to_dict()
    for (o, h) in t:                                                        # C6-C9 trucks
        lane_kg = pulp.lpSum(w_of[key] * xh[key] for key in by_lane[(o, h)])
        prob += data.kg_per_trip * t[(o, h)] >= lane_kg, f"C6_{o}_{h}"
        prob += t[(o, h)] >= data.min_trips * v[(o, h)], f"C7_{o}_{h}"
        prob += lane_kg <= kg_from[o] * v[(o, h)], f"C8_{o}_{h}"
        prob += v[(o, h)] <= open_h[h], f"C9_{o}_{h}"
    if service_floor is not None:                                           # C10 service floor (M2)
        d, alpha = service_floor
        if d not in data.d_values:
            raise ModelDataError(f"no service probabilities for D = {d}")
        p_h = dict(zip(keys, r[f"p_{d}"]))
        prob += (pulp.lpSum(k.loc[f, "n"] * k.loc[f, f"p_{d}"] * x0[f] for f in x0)
                 + pulp.lpSum(n_of[key] * p_h[key] * xh[key] for key in xh)
                 >= alpha * float(k["n"].sum())), "C10_service"

    plan = None                                                             # CBC M2 warm start (step 17e)
    if service_floor is not None and settings.name == "cbc":
        plan = fastest_plan(data, service_floor[0], adoption, forced_closed, fixed_design)
        if plan is not None and plan["service"] >= service_floor[1]:
            hub_plan = plan["hub"].to_dict()
            for f, var in x0.items():
                var.setInitialValue(float(plan["direct"][f]))
            for key, var in xh.items():
                var.setInitialValue(float(hub_plan.get(key, 0.0)))
            for (h, s), var in y.items():
                var.setInitialValue(1 if plan["hubs"].get(h) == s else 0)
            for key in t:
                v[key].setInitialValue(1 if key in plan["lanes"] else 0)
                t[key].setInitialValue(plan["lanes"].get(key, 0.0))
        else:
            plan = None
    solver = settings.solver(warm_start=plan is not None)
    start = time.perf_counter()
    try:
        prob.solve(solver)
    except pulp.PulpSolverError:
        if not getattr(solver, "stopped", False):
            raise
    seconds = time.perf_counter() - start
    stopped = bool(getattr(solver, "stopped", False))
    status = "NotSolved" if stopped else _status(prob)
    gap = None
    if settings.name == "highs" and status in ("Optimal", "Feasible") and getattr(prob, "solverModel", None) is not None:
        g = float(prob.solverModel.getInfo().mip_gap)
        gap = g if math.isfinite(g) and g >= 0 else None
    run_settings = {"adoption": adoption, "forced_closed": tuple(forced_closed), "service_floor": service_floor,
                    "time_limit_s": settings.time_limit_s, "gap_rel": settings.gap_rel, "seed": settings.seed,
                    "fixed_design": fixed_design, "warm_start": plan is not None, "hard_stop": stopped,
                    "solver": settings.name, "mip_gap": gap}
    if status not in ("Optimal", "Feasible"):
        return SolveResult(model=model, status=status, sol_status=None if stopped else prob.sol_status, seconds=seconds,
                           settings=run_settings)

    share0 = pd.Series({f: x0[f].value() or 0.0 for f in x0})
    shareh = pd.Series({key: xh[key].value() or 0.0 for key in xh}, dtype=float)
    if len(shareh):
        shareh.index = pd.MultiIndex.from_tuples(shareh.index, names=["flow_id", "hub_id"])
    costs = {
        "direct": float(sum(k.loc[f, "c_dir"] * share0[f] for f in x0)),
        "last_leg": float(sum(c_last_of[key] * shareh[key] for key in xh)),
        "first_mile_handling": float(sum(data.parcel_cost * n_of[key] * shareh[key] for key in xh)),
        "linehaul": float(sum(trip[key] * (t[key].value() or 0.0) for key in t)),
        "fixed": float(sum(fixed[key] * round(y[key].value() or 0.0) for key in y)),
    }
    flows = pd.concat([pd.DataFrame({"flow_id": share0.index, "route": "direct", "share": share0.to_numpy()}),
                       pd.DataFrame({"flow_id": [f for f, _ in xh], "route": [h for _, h in xh],
                                     "share": [shareh[key] for key in xh]})], ignore_index=True)
    opened = pd.DataFrame([{"hub_id": h, "size": s} for (h, s), var in y.items() if round(var.value() or 0.0) == 1],
                          columns=["hub_id", "size"])
    lane_out = pd.DataFrame([{"origin_state": o, "hub_id": h, "trips": t[(o, h)].value() or 0.0,
                              "active": round(v[(o, h)].value() or 0.0) == 1} for (o, h) in t],
                            columns=["origin_state", "hub_id", "trips", "active"])
    binaries = [var.value() or 0.0 for var in (*y.values(), *v.values())]
    deviation = max((abs(b - round(b)) for b in binaries), default=0.0)
    return SolveResult(model=model, status=status, sol_status=prob.sol_status, objective=float(pulp.value(prob.objective)),
                       costs=costs, service=_service(data, share0, shareh), flows=flows, hubs=opened, lanes=lane_out,
                       seconds=seconds, settings=run_settings, max_binary_deviation=deviation)
