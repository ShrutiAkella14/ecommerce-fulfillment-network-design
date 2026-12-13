"""K29 and K30 for every solved case of a stored scenarios or no-speedup run, without re-solving (CN-78, CN-84).

K29 = modeled mean purchase-to-delivery days, flow-weighted by shipments:
    each route's mean = parcel-weighted mean over its service parcels of handoff + tau + E[transit],
    E[transit] from the stored transit residuals (network_inputs.expected_transit_days).
K30 = tonne-km and average haul, weighted by actual kg:
    direct route km = kg-weighted mean of the parcels' seller-to-customer great-circle km x circuity;
    hub route km = linehaul road km (gateway to hub) + hub-to-CEP3 great-circle km x circuity.
    The first mile (seller to gateway) of a hub route is not modeled and not counted (stated limitation).

A route's days and km do not depend on volume, growth or cost multipliers, only on the typed parameters
that move transit time (departures per week, speeds, dwell) and on the transit design shift (CN-83).
So route options are rebuilt once per (transit phi, typed overrides) and joined to the stored flows.
Proof that the rebuild matches the solve: the on-time shares recomputed from the same flows and the
rebuilt route probabilities must equal the stored service shares (K28), and the flows must add up to
the stored shipments. Library code: no printing.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import pandas as pd

from hubnet.kpis import check_table
from hubnet.network_inputs import (STORED_D, build_inputs, direct_legs, expected_transit_days, hub_legs,
                                   pricing_parcels, service_parcels, transit_coefs)

SOLVED = ("Optimal", "Feasible")
SERVICE_TOL = 1e-6          # absolute, on a share in [0, 1] (solver primal tolerance is 1e-7 per share)
SHIPMENT_TOL = 1e-6         # relative
P_COLS = [f"p_{d}" for d in STORED_D]


class RouteKpiError(ValueError):
    """The stored flows cannot be joined to rebuilt routes, or the inputs do not support the KPIs."""


@dataclass(frozen=True)
class RouteTables:
    direct: pd.DataFrame            # flow_id, p_<D>, lead_days, km
    hub: pd.DataFrame               # flow_id, hub_id, p_<D>, lead_days, km
    kg_per_shipment: pd.Series      # flow_id -> actual kg per shipment (constant across volume and growth)
    inputs_passed: bool


def _wmean(frame: pd.DataFrame, keys: list[str], col: str, weight: pd.Series) -> pd.DataFrame:
    num = (frame[col] * weight).groupby([frame[k] for k in keys]).sum()
    den = weight.groupby([frame[k] for k in keys]).sum()
    return (num / den).rename(col).reset_index()


def route_tables(frames: Mapping[str, pd.DataFrame], values: Mapping[str, float], rent: float,
                 transit_phi: float | None = None) -> RouteTables:
    """Every commodity's direct route and every kept hub route with p_<D>, mean days and km."""
    ni = build_inputs(frames, values, rent, transit_phi=transit_phi)
    comm, kept = ni.commodities, ni.routes
    regions = dict(zip(frames["origin_gateway"]["origin_state"], frames["origin_gateway"]["region_code"]))
    pp = pricing_parcels(frames["parcels"], comm, frames["dist_origin_cep3"], regions)
    sp = service_parcels(pp)
    tc = transit_coefs(frames["transit_fit"].iloc[0], frames["transit_coef"], frames["transit_range"],
                       frames["transit_resid"]["resid"], design_phi=transit_phi)
    circuity = float(values["linehaul.circuity"])

    dl = direct_legs(tc, sp)
    dl["lead_days"] = dl["handoff_days"] + expected_transit_days(tc, dl["mu"])
    kg_w = pp["actual_kg"].astype(float) * pp["parcels"].astype(float)
    km = pp.assign(km=pp["distance_km"].astype(float) * circuity)
    direct = (comm.loc[:, ["flow_id", *P_COLS]]
              .merge(_wmean(dl, ["flow_id"], "lead_days", dl["parcels"]), on="flow_id", how="left")
              .merge(_wmean(km, ["flow_id"], "km", kg_w), on="flow_id", how="left"))

    hl = hub_legs(tc, sp, kept, ni.hubs, ni.lanes, values)
    hl["lead_days"] = hl["handoff_days"] + hl["tau_days"] + expected_transit_days(tc, hl["mu"])
    road = kept.merge(ni.lanes.loc[:, ["origin_state", "hub_id", "road_km"]], on=["origin_state", "hub_id"], how="left")
    hub = (road.assign(km=road["road_km"] + road["km_hd"].astype(float) * circuity)
               .loc[:, ["flow_id", "hub_id", *P_COLS, "km"]]
               .merge(_wmean(hl, ["flow_id", "hub_id"], "lead_days", hl["parcels"]), on=["flow_id", "hub_id"], how="left"))
    for name, frame in (("direct", direct), ("hub", hub)):
        if frame[["lead_days", "km"]].isna().any().any():
            raise RouteKpiError(f"a {name} route has no mean days or km")
    kgps = (comm["base_actual_kg"].astype(float) / comm["base_shipments"].astype(float)).set_axis(comm["flow_id"])
    return RouteTables(direct, hub, kgps, ni.passed)


def case_kpis(flows: Sequence[Mapping], tables: RouteTables) -> dict:
    """K29, K30 and the recomputed K28 shares for one case's stored flows."""
    f = pd.DataFrame(list(flows), columns=["flow_id", "route", "hub_id", "shipments"])
    if f.empty:
        raise RouteKpiError("a solved case has no stored flows")
    direct = f[f["route"] == "direct"].merge(tables.direct, on="flow_id", how="left")
    via = f[f["route"] != "direct"].merge(tables.hub, on=["flow_id", "hub_id"], how="left")
    allf = pd.concat([direct, via], ignore_index=True)
    if allf[["lead_days", "km", *P_COLS]].isna().any().any():
        missing = allf.loc[allf["km"].isna(), ["flow_id", "route"]].head(3).values.tolist()
        raise RouteKpiError(f"stored flows without a rebuilt route, e.g. {missing}")
    n = allf["shipments"].astype(float)
    kg = n * allf["flow_id"].map(tables.kg_per_shipment)
    if kg.isna().any():
        raise RouteKpiError("a stored flow has no commodity")
    tkm = (kg * allf["km"]).sum()
    return {"shipments": float(n.sum()), "actual_kg": float(kg.sum()),
            "mean_lead_days": float((n * allf["lead_days"]).sum() / n.sum()),
            "tonne_km": float(tkm / 1000.0), "avg_haul_km": float(tkm / kg.sum()),
            "service": {d: float((n * allf[f"p_{d}"]).sum() / n.sum()) for d in STORED_D}}


def case_checks(source_run: int, row: Mapping, k: Mapping) -> list[dict]:
    """The rebuild matches the solve: flows add up to the stored shipments; recomputed K28 = stored K28."""
    case = f"{source_run}:{row['scenario_id']}@{row['volume_level']}"
    stored_n = float(row["shipments"])
    ship_ok = abs(k["shipments"] - stored_n) <= SHIPMENT_TOL * max(1.0, stored_n)
    gaps = {d: abs(k["service"][d] - float(row[f"service_{d}"])) for d in STORED_D if row.get(f"service_{d}") is not None}
    worst = max(gaps.values()) if gaps else float("nan")
    svc_ok = bool(gaps) and worst <= SERVICE_TOL
    return [*check_table({"flows_add_up_to_stored_shipments": ship_ok}, "identity", case,
                         f"{k['shipments']:,.4f} vs stored {stored_n:,.4f}"),
            *check_table({"service_recomputed_equals_stored": svc_ok}, "identity", case,
                         f"largest gap {worst:.2e} over D = {', '.join(map(str, sorted(gaps)))}")]


SOURCE_COMMANDS = ("scenarios", "no-speedup")
VARIANT_ONLY = ("transit.", "base_run.")      # keys a no-speedup snapshot adds on top of the usual ones (CN-83)


def source_phi(command: str, snapshot: Sequence[Mapping]) -> float | None:
    """The transit trend phi a source run was solved with: None (stored shift) or the CN-83 variant's phi."""
    if command != "no-speedup":
        return None
    phi = [r["value"] for r in snapshot if r["param_key"] == "transit.design_trend_phi"]
    if len(phi) != 1 or phi[0] is None:
        raise RouteKpiError("the no-speedup run has no transit.design_trend_phi in its snapshot")
    return float(phi[0])


def snapshot_mismatches(source: Sequence[Mapping], current: Sequence[Mapping]) -> list[str]:
    """Keys of a source run's snapshot that are missing from, or differ in, the current snapshot.

    The no-speedup run's own keys (transit.*, base_run.*) are skipped; its phi is applied separately.
    """
    from hubnet.no_speedup import snapshot_mismatches as diff

    return diff([r for r in source if not r["param_key"].startswith(VARIANT_ONLY)], current)


@dataclass
class Source:
    run_id: int
    command: str                              # scenarios | no-speedup
    summary: Sequence[Mapping]                # scenario_summary rows of the run
    flows: Mapping[tuple, Sequence[Mapping]]  # (scenario_id, volume_level) -> stored flow rows
    transit_phi: float | None = None          # None: the stored design shift; 0.0 for no-speedup (CN-83)


@dataclass
class RouteKpiResult:
    rows: list[dict] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    snapshot: list[dict] = field(default_factory=list)
    inputs_failed: list[str] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        return [*(f"inputs failed for {k}" for k in self.inputs_failed),
                *(f"{c['case_id']} {c['check_name']}" for c in self.checks if not c["passed"])]

    @property
    def passed(self) -> bool:
        return bool(self.rows) and not self.problems

    @property
    def note(self) -> str:
        bad = self.problems
        if not self.rows:
            return "no solved case"
        return "all cases checked" if not bad else f"{len(bad)} problem(s): " + "; ".join(bad[:5])


def run_route_kpis(sources: Sequence[Source], overrides_for, tables_for, snapshot: Sequence[dict]) -> RouteKpiResult:
    """K29 / K30 for every solved case of every source run.

    overrides_for(scenario_id) -> tuple of typed-parameter overrides of that scenario;
    tables_for(transit_phi, overrides) -> RouteTables (the caller caches nothing; this function does).
    """
    out = RouteKpiResult(snapshot=list(snapshot))
    cache: dict[tuple, RouteTables] = {}
    for src in sources:
        for row in src.summary:
            if row["status"] not in SOLVED:
                continue
            key = (src.transit_phi, tuple(overrides_for(row["scenario_id"])))
            if key not in cache:
                cache[key] = tables_for(*key)
                if not cache[key].inputs_passed:
                    out.inputs_failed.append(f"phi {key[0]} overrides {dict(key[1])}")
            k = case_kpis(src.flows.get((row["scenario_id"], row["volume_level"]), []), cache[key])
            out.checks += case_checks(src.run_id, row, k)
            out.rows.append({"source_run_id": int(src.run_id), "scenario_id": row["scenario_id"],
                             "volume_level": row["volume_level"], "shipments": k["shipments"],
                             "actual_kg": k["actual_kg"], "mean_lead_days": k["mean_lead_days"],
                             "tonne_km": k["tonne_km"], "avg_haul_km": k["avg_haul_km"]})
    return out


def kpi_lines(result: RouteKpiResult, sources: Sequence[Source]) -> list[str]:
    """Lines printed by `hubnet kpis`: one per case, then the check count."""
    model = {(s.run_id, r["scenario_id"], r["volume_level"]): r["model"] for s in sources for r in s.summary}
    lines = ["run  scenario              level     model  mean days  tonne-km      avg haul km"]
    for r in result.rows:
        m = model.get((r["source_run_id"], r["scenario_id"], r["volume_level"]), "")
        lines.append(f"{r['source_run_id']:<4} {r['scenario_id']:<21} {r['volume_level']:<9} {m:<6} "
                     f"{r['mean_lead_days']:>9.3f}  {r['tonne_km']:>12,.0f}  {r['avg_haul_km']:>11.1f}")
    failed = sum(not c["passed"] for c in result.checks)
    lines.append(f"Checks: {len(result.checks) - failed} of {len(result.checks)} pass; {len(result.rows)} solved cases")
    return lines
