"""The "no further speed-up" transit variant (CN-83; Phase 6 open item 2; Phase 10 step 18l).

The base design-year transit times carry the June-to-July 2018 speed-up one more month (trend phi = 1.0,
CN-65 / CN-67). This variant holds the design step at the July 2018 level (phi = 0) and re-runs only what
transit touches: S00 (the status quo and its M0 service KPIs), S01 (the S08 comparator) and S08 at both
volume levels, and the SW9 cost-to-serve frontier. The variant shift is re-derived from the stored month
effects of the same transit run (network_inputs.design_shift_at); no new transit run is stored, so the
latest PASS fit-transit run stays the base.

Cost (M1) does not use transit, so S00 and S01 must equal the base scenarios run to the cent with the same
hubs; a mismatch is a failed check and fails the run. The variant is stored as its own run (command
no-speedup), never as a scenarios or sensitivity run, so the latest PASS base runs stay the ones later
phases read. Library code: no printing.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from hubnet.config import BaseConfig, ScenarioSpec, SweepSpec
from hubnet.kpis import STORED_D, check_table

VARIANT_PHI = 0.0
SCENARIO_IDS = ("S00_status_quo", "S01_base", "S08_service_target")
COST_IDS = ("S00_status_quo", "S01_base")       # M0 / M1: independent of transit
SWEEP_ID = "SW9"
COST_TOL = 0.01                                  # BRL
CHECK_NAME = "cost_and_hubs_equal_base_run"
SOLVED = ("Optimal", "Feasible")


class NoSpeedupError(ValueError):
    """The variant cannot run, or cannot be compared like for like with the base runs."""


def select_scenarios(specs: Mapping[str, ScenarioSpec]) -> dict[str, ScenarioSpec]:
    """S00, S01 and S08 in file order; every comparator must be among them."""
    missing = [sid for sid in SCENARIO_IDS if sid not in specs]
    if missing:
        raise NoSpeedupError(f"scenarios.yaml has no {', '.join(missing)}")
    chosen = {sid: spec for sid, spec in specs.items() if sid in SCENARIO_IDS}
    for sid, spec in chosen.items():
        if spec.comparator is not None and spec.comparator not in chosen:
            raise NoSpeedupError(f"{sid} compares with {spec.comparator}, which the variant does not run")
    if chosen["S08_service_target"].model != "M2":
        raise NoSpeedupError("S08_service_target must be the M2 service-target scenario")
    return chosen


def check_sweep(spec: SweepSpec) -> SweepSpec:
    if spec.sweep_id != SWEEP_ID or spec.kind != "service_target":
        raise NoSpeedupError(f"the variant needs the SW9 service-target sweep, got {spec.sweep_id} ({spec.kind})")
    return spec


def _cfg(key: str, value: float, unit: str, source: str) -> dict:
    return {"param_key": key, "value": float(value), "low": None, "high": None, "unit": unit, "class": "CFG",
            "source": source, "is_pointer": False}


def variant_snapshot(snapshot: Sequence[Mapping], base_shift: float, variant_shift: float,
                     base_runs: Mapping[str, int]) -> list[dict]:
    """The usual parameter snapshot plus what makes this run the variant: phi, both shifts, the base runs."""
    extra = [_cfg("transit.design_trend_phi", VARIANT_PHI, "phi", "CN-83 variant (base: stored trend_phi)"),
             _cfg("transit.design_shift", variant_shift, "log days", "CN-83: July 2018 month effect"),
             _cfg("transit.design_shift_base", base_shift, "log days", "stored design_shift of the transit run"),
             *[_cfg(f"base_run.{c}", r, "run_id", f"latest PASS {c} run compared with")
               for c, r in sorted(base_runs.items())]]
    keys = {r["param_key"] for r in snapshot}
    clash = [r["param_key"] for r in extra if r["param_key"] in keys]
    if clash:
        raise NoSpeedupError(f"snapshot already has {', '.join(clash)}")
    return [dict(r) for r in snapshot] + extra


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=1e-12, abs_tol=1e-12)


def snapshot_mismatches(base_rows: Sequence[Mapping], variant_rows: Sequence[Mapping]) -> list[str]:
    """Parameter keys whose value differs between a base run and the variant (or are missing in the variant).

    Every parameter, solver setting, volume level and source run of the base run must be the same, so the
    only difference between the two runs is the transit design step.
    """
    variant = {r["param_key"]: r["value"] for r in variant_rows}
    return sorted(r["param_key"] for r in base_rows
                  if r["param_key"] not in variant or not _same(r["value"], variant[r["param_key"]]))


def cost_checks(variant_summary: Sequence[Mapping], base_summary: Sequence[Mapping]) -> list[dict]:
    """S00 and S01 at every level: solved in both runs, cost within one cent, same hub vector."""
    base = {(r["scenario_id"], r["volume_level"]): r for r in base_summary}
    rows = []
    for v in (r for r in variant_summary if r["scenario_id"] in COST_IDS):
        key = (v["scenario_id"], v["volume_level"])
        b = base.get(key)
        if b is None:
            ok, detail = False, "no base row"
        elif v["status"] not in SOLVED or b["status"] not in SOLVED:
            ok, detail = False, f"status {v['status']} vs base {b['status']}"
        else:
            diff = float(v["total_cost"]) - float(b["total_cost"])
            ok = abs(diff) <= COST_TOL and v["hub_vector"] == b["hub_vector"]
            detail = (f"cost {float(v['total_cost']):,.2f} vs base {float(b['total_cost']):,.2f} ({diff:+.4f}); "
                      f"hubs [{v['hub_vector'] or 'none'}] vs [{b['hub_vector'] or 'none'}]")
        rows += check_table({CHECK_NAME: ok}, "identity", f"{key[0]}@{key[1]}#cn83", detail)
    if not rows:
        rows = check_table({CHECK_NAME: False}, "identity", "cn83", "no S00 / S01 rows in the variant")
    return rows


def frontier(points: Sequence[Mapping], d: int) -> dict:
    """One SW9 slice: feasible floors, cost and hubs at the last feasible floor, first infeasible floor."""
    pts = sorted((p for p in points if p["sweep_id"] == SWEEP_ID and p["d_days"] == d), key=lambda p: p["value"])
    ok = [p for p in pts if p["status"] in SOLVED]
    bad = [p for p in pts if p["status"] not in SOLVED]
    last = ok[-1] if ok else None
    return {"d": d, "points": len(pts), "feasible": len(ok),
            "first_floor": float(pts[0]["value"]) if pts else None,
            "last_floor": None if last is None else float(last["value"]),
            "cost": None if last is None else float(last["total_cost"]),
            "hubs": None if last is None else int(last["n_hubs_s"]) + int(last["n_hubs_l"]),
            "first_infeasible": float(bad[0]["value"]) if bad else None}


@dataclass
class VariantResult:
    scenarios: object                 # ScenarioResult
    sweep: object                     # SensitivityResult
    checks: list[dict] = field(default_factory=list)
    snapshot: list[dict] = field(default_factory=list)
    shifts: tuple[float, float] = (0.0, 0.0)          # (base, variant), log scale

    @property
    def all_checks(self) -> list[dict]:
        return [*self.scenarios.checks, *self.sweep.checks, *self.checks]

    @property
    def problems(self) -> list[str]:
        return [*self.scenarios.problems, *self.sweep.problems,
                *(f"{c['case_id']} {c['check_name']}" for c in self.checks if not c["passed"])]

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def note(self) -> str:
        bad = self.problems
        return "all cases checked" if not bad else f"{len(bad)} problem(s): " + "; ".join(bad[:5])


def run_variant(specs: Mapping[str, ScenarioSpec], sweep: SweepSpec, scenario_build, sweep_build, base: BaseConfig,
                snapshot: Sequence[dict], base_summary: Sequence[Mapping], shifts: tuple[float, float],
                settings=None) -> VariantResult:
    """S00 / S01 / S08 at both levels (no robustness checks), then SW9, then the cost checks."""
    from hubnet.scenarios import run_scenarios
    from hubnet.sensitivity import run_sweeps

    scen = run_scenarios(select_scenarios(specs), scenario_build, base, snapshot, settings=settings)
    sw = run_sweeps([check_sweep(sweep)], sweep_build, base, (), settings=settings)
    return VariantResult(scenarios=scen, sweep=sw, checks=cost_checks(scen.summary, base_summary),
                         snapshot=list(snapshot), shifts=shifts)


def _pct(x) -> str:
    return "-" if x is None else f"{100 * float(x):.2f}%"


def _cost(x) -> str:
    return "-" if x is None else f"R$ {float(x):,.2f}"


def _at(f: Mapping) -> str:
    return "-" if f["cost"] is None else f"{_cost(f['cost'])} ({f['hubs']} hubs)"


def comparison_lines(result: VariantResult, base_summary: Sequence[Mapping], base_points: Sequence[Mapping],
                     base_runs: Mapping[str, int]) -> list[str]:
    """Lines printed by `hubnet no-speedup`: base -> variant for every number the variant changes."""
    b_shift, v_shift = result.shifts
    lines = [f"Design transit shift (log): base {b_shift:+.6f} -> variant {v_shift:+.6f} (phi {VARIANT_PHI:g}); "
             f"design transit days x {math.exp(v_shift - b_shift):.4f} vs base",
             f"Base runs: scenarios {base_runs['scenarios']}, sensitivity {base_runs['sensitivity']}"]
    base = {(r["scenario_id"], r["volume_level"]): r for r in base_summary}
    for level in dict.fromkeys(r["volume_level"] for r in result.scenarios.summary):
        rows = [r for r in result.scenarios.summary if r["volume_level"] == level]
        lines.append(f"{level} (V = {float(rows[0]['volume']):g}):")
        for v in rows:
            b = base.get((v["scenario_id"], level), {})
            shares = "; ".join(f"{d} d {_pct(b.get(f'service_{d}'))} -> {_pct(v[f'service_{d}'])}" for d in STORED_D)
            lines.append(f"  {v['scenario_id']:<20} {v['model']} {v['status']}: within {shares}")
            if v["model"] == "M2":
                pct = v["delta_cost_pct"]
                b_pct = b.get("delta_cost_pct")
                lines.append(f"    {b.get('note') or '-'} -> {v['note'] or '-'}")
                lines.append(f"    cost {_cost(b.get('total_cost'))} -> {_cost(v['total_cost'])}; vs S01 "
                             f"{'-' if b_pct is None else f'{100 * float(b_pct):+.2f}%'} -> "
                             f"{'-' if pct is None else f'{100 * pct:+.2f}%'}; hubs [{b.get('hub_vector') or 'none'}] "
                             f"-> [{v['hub_vector'] or 'none'}]")
    lines.append("SW9 frontier (base -> variant): D, floors tried / feasible, last feasible floor, its cost and hubs, "
                 "first infeasible floor")
    for d in sorted({p["d_days"] for p in result.sweep.points if p["d_days"] is not None}):
        b, v = frontier(base_points, d), frontier(result.sweep.points, d)
        lines.append(f"  D = {d:>2}: {b['points']}/{b['feasible']} -> {v['points']}/{v['feasible']}; "
                     f"last {_pct(b['last_floor'])} -> {_pct(v['last_floor'])}; "
                     f"{_at(b)} -> {_at(v)}; "
                     f"infeasible {_pct(b['first_infeasible'])} -> {_pct(v['first_infeasible'])}")
    for c in result.checks:
        lines.append(f"cn83 {c['case_id']}: {'PASS' if c['passed'] else 'FAIL'} ({c['detail']})")
    checks = result.all_checks
    failed = sum(not c["passed"] for c in checks)
    lines.append(f"Checks: {len(checks) - failed} of {len(checks)} pass; {len(result.scenarios.summary)} cases and "
                 f"{len(result.sweep.points)} points in {result.scenarios.seconds + result.sweep.seconds:.0f} s")
    return lines
