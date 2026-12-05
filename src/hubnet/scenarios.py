"""One-factor scenarios S00-S09 at both volume levels (spec Sec. 14) and the Sec. 13 robustness checks.

Each scenario changes one factor against its comparator (config/scenarios.yaml, checked by
load_scenarios). Every scenario is solved at the observed level (V = 1) and the scaled level (V_scale);
every solved case is audited with the identity checks before it is stored, and its cost is compared
with its comparator at the same level. A case without a solution keeps its row with its status and no
cost (database rule; version-1 guard). Library code: progress is logged, never printed.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from hubnet.config import MULTIPLIER_TARGETS, BaseConfig, ScenarioSpec, scenario_factors
from hubnet.kpis import (SUMMARY_METRICS, check_table, compute_kpis, flow_table, hub_table, linehaul_table,
                         status_fields)
from hubnet.optimize.checks import SolutionCheckError, check_m0_identity, solution_checks
from hubnet.optimize.models import ModelData, SolverSettings, evaluate_status_quo, solve_hub_network
from hubnet.optimize.results import SolveResult

log = logging.getLogger(__name__)

SOLVED = ("Optimal", "Feasible")
MODELED_SCENARIOS = ("S00_status_quo", "S01_base", "S02_demand_low", "S03_demand_high")
ROBUSTNESS_TOL = 0.005                     # spec Sec. 13: same hubs and cost within 0.5%
SCENARIO_FACTORS = {"hubs_allowed", "growth_case", "close_busiest_hub", "adoption", "service_target",
                    *(f"{t}_multiplier" for t in MULTIPLIER_TARGETS)}


@dataclass(frozen=True)
class Case:
    """Model data for one (volume, growth case, parameter overrides); passed is the step-13 input gate."""
    data: ModelData | None
    passed: bool
    note: str | None = None
    payload_kg: float | None = None        # truck payload Q (billable kg), for truck fill


Builder = Callable[[float, str, Mapping[str, float]], Case]


@dataclass
class ScenarioResult:
    summary: list[dict] = field(default_factory=list)
    hubs: list[dict] = field(default_factory=list)
    flows: list[dict] = field(default_factory=list)
    linehaul: list[dict] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    snapshot: list[dict] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def problems(self) -> list[str]:
        """What makes the run FAIL: a case not solved or in error, an infeasible M0 / M1, a failed check.

        An infeasible M2 (the service target cannot be met) and a NotApplicable case are results.
        """
        bad = [f"{s['scenario_id']}@{s['volume_level']} {s['status']}" for s in self.summary
               if s["status"] in ("NotSolved", "Error") or (s["status"] == "Infeasible" and s["model"] != "M2")]
        return bad + [f"{c['case_id']} {c['check_name']}" for c in self.checks if not c["passed"]]

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def note(self) -> str:
        bad = self.problems
        return "all cases checked" if not bad else f"{len(bad)} problem(s): " + "; ".join(bad[:5])


def value_class(scenario_id: str, volume_level: str) -> str:
    """Modeled: the status quo, the base and the forecast band at the observed volume. Every hypothetical
    shock and every scaled-volume row is a Scenario value, never an observed Olist result (A1)."""
    return "Modeled" if volume_level == "observed" and scenario_id in MODELED_SCENARIOS else "Scenario"


def busiest_hub(hubs: Sequence[Mapping]) -> str | None:
    """The opened hub with the highest throughput in parcels (ties: the first hub id)."""
    if not hubs:
        return None
    return sorted(hubs, key=lambda h: (-h["throughput_parcels"], h["hub_id"]))[0]["hub_id"]


def _overrides(factors: Mapping) -> tuple:
    """Typed-parameter overrides (e.g. network.departures_per_week) among a scenario's factors."""
    return tuple(sorted((k, float(v)) for k, v in factors.items() if k not in SCENARIO_FACTORS))


class _Level:
    """Runs every scenario at one volume level, in file order (a comparator always runs first)."""

    def __init__(self, level, specs: Mapping[str, ScenarioSpec], build: Builder, settings: SolverSettings,
                 out: ScenarioResult):
        self.level, self.specs, self.build, self.settings, self.out = level, specs, build, settings, out
        self.cache: dict = {}
        self.rows: dict[str, dict] = {}
        self.hubs: dict[str, list[dict]] = {}

    def case(self, growth: str, overrides: tuple) -> Case:
        key = (growth, overrides)
        if key not in self.cache:
            self.cache[key] = self.build(self.level.volume, growth, dict(overrides))
        return self.cache[key]

    def _row(self, spec: ScenarioSpec, status: dict, kpis: dict, checks_ok, note) -> dict:
        comp = self.rows.get(spec.comparator) if spec.comparator else None
        delta = pct = None
        if kpis["total_cost"] is not None and comp is not None and comp["total_cost"] is not None:
            delta = kpis["total_cost"] - comp["total_cost"]
            pct = delta / comp["total_cost"] if comp["total_cost"] > 0 else None
        return {"scenario_id": spec.scenario_id, "volume_level": self.level.name, "volume": self.level.volume,
                "model": spec.model, "comparator_id": spec.comparator, "change_key": spec.change_key,
                "change_value": spec.change_label, "value_class": value_class(spec.scenario_id, self.level.name),
                **status, "shipments": kpis["shipments"], "billable_kg": kpis["billable_kg"],
                **{c: kpis[c] for c in SUMMARY_METRICS},
                "delta_cost": delta, "delta_cost_pct": pct, "checks_passed": checks_ok, "note": note}

    def not_applicable(self, spec: ScenarioSpec, data: ModelData, note: str) -> None:
        """A scenario not defined at this level (S06 without an S01 hub): its row, no metric, a note."""
        status = {"status": "NotApplicable", "sol_status": None, "mip_gap": None, "solve_seconds": None}
        kpis = compute_kpis(data, SolveResult(model=spec.model, status="NotSolved"))
        self.rows[spec.scenario_id] = self._row(spec, status, kpis, None, note)

    def identity(self, data: ModelData) -> None:
        """Identity 7 once per level, on the unshocked central-growth data."""
        try:
            ok, detail = check_m0_identity(data, self.settings), None
        except SolutionCheckError as exc:
            ok, detail = False, str(exc)[:200]
        self.out.checks += check_table({"7_all_closed_equals_m0": ok}, "identity", f"identity@{self.level.name}", detail)

    def solve(self, spec: ScenarioSpec, factors: Mapping, data: ModelData) -> tuple[SolveResult | None, str | None]:
        """Solve one scenario; (None, note) when it is not defined at this level."""
        if spec.model == "M0":
            return evaluate_status_quo(data), None
        if factors["close_busiest_hub"]:
            base = self.rows.get("S01_base")
            if base is None or base["status"] not in SOLVED:
                return None, "S01 has no solution at this volume level"
            hubs = self.hubs.get("S01_base", [])
            closed = busiest_hub(hubs)
            if closed is None:
                return None, "S01 opens no hub at this volume level; there is no hub to close"
            design = tuple((h["hub_id"], h["size"]) for h in hubs if h["hub_id"] != closed)
            return solve_hub_network(data, adoption=factors["adoption"], forced_closed=(closed,),
                                     fixed_design=design, settings=self.settings), f"closed {closed}"
        floor = None
        if factors["service_target"] is not None:
            d, delta = factors["service_target"]
            base = self.rows.get("S01_base")
            if base is None or base[f"service_{d}"] is None:
                return None, "S01 has no solution at this volume level"
            floor = (d, round(base[f"service_{d}"] + delta, 6))
        note = None if floor is None else f"service floor: share within {floor[0]} days >= {floor[1]:.6f}"
        return solve_hub_network(data, adoption=factors["adoption"], service_floor=floor,
                                 settings=self.settings), note

    def scenario(self, spec: ScenarioSpec) -> None:
        sid, case_id = spec.scenario_id, f"{spec.scenario_id}@{self.level.name}"
        factors = scenario_factors(self.specs, sid)
        built = self.case(factors["growth_case"], _overrides(factors))
        if not built.passed or built.data is None:
            result = SolveResult(model=spec.model, status="Error")
            kpis = (compute_kpis(built.data, result) if built.data is not None
                    else {**{c: None for c in SUMMARY_METRICS}, "shipments": None, "billable_kg": None})
            self.rows[sid] = self._row(spec, status_fields(result), kpis, None, built.note or "inputs failed")
            return
        data = built.data
        for t in MULTIPLIER_TARGETS:
            m = factors[f"{t}_multiplier"]
            if m != 1:
                data = data.scaled(t, m)
        result, note = self.solve(spec, factors, data)
        if result is None:
            self.not_applicable(spec, data, note)
            log.info("%s: NotApplicable (%s)", case_id, note)
            return
        if result.settings.get("hard_stop"):
            cap = self.settings.time_limit_s + self.settings.hard_stop_grace_s
            note = (f"{note}; " if note else "") + f"solver stopped at the wall-clock limit ({cap:g} s)"
        kpis = compute_kpis(data, result)
        checks_ok = None
        if result.has_solution:
            try:
                checks = solution_checks(data, result)
            except SolutionCheckError as exc:
                checks, note = {"solution_checks_ran": False}, str(exc)[:200]
            checks_ok = all(checks.values())
            self.out.checks += check_table(checks, "scenario", case_id)
            key = {"scenario_id": sid, "volume_level": self.level.name}
            hubs = hub_table(data, result)
            self.hubs[sid] = hubs
            self.out.hubs += [{**key, **h} for h in hubs]
            self.out.flows += [{**key, **f} for f in flow_table(data, result)]
            self.out.linehaul += [{**key, **r} for r in linehaul_table(data, result, built.payload_kg)]
        self.rows[sid] = row = self._row(spec, status_fields(result), kpis, checks_ok, note)
        log.info("%s: %s %s %s", case_id, result.status,
                 "" if row["total_cost"] is None else f"R$ {row['total_cost']:,.0f}",
                 "" if row["hub_vector"] is None else f"[{row['hub_vector']}]")

    def robustness(self, name: str, overrides: Mapping[str, float]) -> None:
        """Spec Sec. 13: S01 re-solved with looser routing or all candidates; same hubs, cost within 0.5%."""
        base = self.rows.get("S01_base")
        case_id = f"S01_base@{self.level.name}#{name}"
        detail, ok = None, False
        built = self.case("central", tuple(sorted((k, float(v)) for k, v in overrides.items())))
        if base is None or base["status"] not in SOLVED:
            detail = "S01 has no solution at this volume level"
        elif not built.passed or built.data is None:
            detail = built.note or "inputs failed"
        else:
            result = solve_hub_network(built.data, settings=self.settings)
            if not result.has_solution:
                detail = f"check solve {result.status}"
            else:
                kpis = compute_kpis(built.data, result)
                cost, hubs = kpis["total_cost"], kpis["hub_vector"]
                change = cost / base["total_cost"] - 1 if base["total_cost"] > 0 else 0.0
                ok = hubs == base["hub_vector"] and abs(change) <= ROBUSTNESS_TOL
                detail = (f"{', '.join(f'{k}={v:g}' for k, v in sorted(overrides.items()))}: cost {cost:,.2f} vs "
                          f"{base['total_cost']:,.2f} ({change:+.3%}); hubs [{hubs}] vs [{base['hub_vector']}]")
        self.out.checks += check_table({"13_same_hubs_cost_within_0.5pct": ok}, "robustness", case_id, detail)
        log.info("%s: %s %s", case_id, "PASS" if ok else "FAIL", detail)

    def run(self, robustness: Sequence[tuple[str, Mapping[str, float]]]) -> list[dict]:
        central = self.case("central", ())
        if central.passed and central.data is not None:
            self.identity(central.data)
        for spec in self.specs.values():
            self.scenario(spec)
        for name, overrides in robustness:
            self.robustness(name, overrides)
        return list(self.rows.values())


def run_scenarios(specs: Mapping[str, ScenarioSpec], build: Builder, base: BaseConfig, snapshot: Sequence[dict] = (),
                  settings: SolverSettings | None = None,
                  robustness: Sequence[tuple[str, Mapping[str, float]]] = ()) -> ScenarioResult:
    """Every scenario at every volume level of base.yaml, then the robustness checks of each level."""
    from hubnet.sensitivity import solver_settings

    settings = settings or solver_settings(base)
    out = ScenarioResult(snapshot=list(snapshot))
    start = time.perf_counter()
    for level in base.volume_levels:
        log.info("volume level %s (V = %g)", level.name, level.volume)
        out.summary += _Level(level, specs, build, settings, out).run(robustness)
    out.seconds = time.perf_counter() - start
    return out


def network_builder(frames, values: Mapping[str, float], rent: float, transit_phi: float | None = None) -> Builder:
    """The real builder: step-13 inputs at a volume and growth case with parameter overrides (transit_phi: CN-83)."""
    from hubnet.network_inputs import build_inputs

    def build(volume: float, growth_case: str, overrides: Mapping[str, float]) -> Case:
        ni = build_inputs(frames, {**values, **overrides}, rent, volume=volume, growth_case=growth_case,
                          transit_phi=transit_phi)
        failed = [name for name, ok in ni.checks.items() if not ok]
        note = ("inputs failed: " + ", ".join(failed)) if failed else None
        return Case(ModelData.from_network_inputs(ni), not failed, note, ni.costs.truck_payload_kg)
    return build


def robustness_cases(params) -> list[tuple[str, dict[str, float]]]:
    """Spec Sec. 13 check levels from parameters.yaml: routing at its high bounds, candidates at 0%."""
    return [("pruning", {"network.l_max_km": params["network.l_max_km"].high, "network.rho": params["network.rho"].high}),
            ("threshold", {"network.candidate_threshold_share": params["network.candidate_threshold_share"].low})]


def scenario_summary(result: ScenarioResult) -> list[str]:
    """Lines printed by `hubnet scenarios`: one per case, then the robustness checks and the totals."""
    lines = []
    for level in dict.fromkeys(s["volume_level"] for s in result.summary):
        rows = [s for s in result.summary if s["volume_level"] == level]
        lines.append(f"{level} (V = {rows[0]['volume']:g}):")
        for s in rows:
            if s["total_cost"] is None:
                lines.append(f"  {s['scenario_id']:<26} {s['model']} {s['status']}: {s['note'] or ''}")
                continue
            delta = "" if s["delta_cost_pct"] is None else f" {s['delta_cost_pct']:+.2%} vs {s['comparator_id']}"
            lines.append(f"  {s['scenario_id']:<26} {s['model']} {s['status']} R$ {s['total_cost']:,.2f}{delta} "
                         f"[{s['hub_vector'] or 'no hub'}]")
    for c in (c for c in result.checks if c["case_kind"] == "robustness"):
        lines.append(f"robustness {c['case_id']}: {'PASS' if c['passed'] else 'FAIL'} ({c['detail']})")
    failed = sum(not c["passed"] for c in result.checks)
    lines.append(f"Checks: {len(result.checks) - failed} of {len(result.checks)} pass; "
                 f"{len(result.summary)} cases in {result.seconds:.0f} s")
    return lines
