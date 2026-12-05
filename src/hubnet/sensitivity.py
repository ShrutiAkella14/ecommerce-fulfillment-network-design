"""One-way sweeps, the 2-D decision map and switch points (spec Sec. 15).

A sweep changes one input over its grid (config/sensitivity.yaml) and solves M1 at every point (M2
for the SW9 service frontier). Every point keeps its row with its status; a point without a solution
carries no metric (database rule), and every solved point is audited with the identity checks before
it is stored. Switch points, where the opened-hub vector changes, are read from the solved rows,
never eyeballed. Library code: progress is logged, never printed.
"""
from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from hubnet.config import BaseConfig, SweepSpec
from hubnet.kpis import POINT_METRICS, check_table, compute_kpis, status_fields
from hubnet.optimize.checks import SolutionCheckError, check_m0_identity, solution_checks
from hubnet.optimize.models import ModelData, SolverSettings, evaluate_status_quo, solve_hub_network
from hubnet.optimize.results import SolveResult

log = logging.getLogger(__name__)

MAX_FRONTIER_POINTS = 101            # SW9 stops at the first point without a solution, or here
SOLVED = ("Optimal", "Feasible")


@dataclass(frozen=True)
class Built:
    """Model data for one (volume, parameter overrides) case; passed is the step-13 input gate."""
    data: ModelData | None
    passed: bool
    note: str | None = None


Builder = Callable[[float, Mapping[str, float]], Built]


@dataclass
class SensitivityResult:
    sweeps: tuple[str, ...]
    points: list[dict] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    switches: list[dict] = field(default_factory=list)
    snapshot: list[dict] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def problems(self) -> list[str]:
        """What makes the run FAIL: a point not solved or in error, an infeasible M1, a failed check.

        An infeasible M2 point is a result (the frontier's boundary), not a problem.
        """
        bad = [f"{p['sweep_id']} point {p['point_no']} {p['status']}" for p in self.points
               if p["status"] in ("NotSolved", "Error") or (p["status"] == "Infeasible" and p["model"] == "M1")]
        return bad + [f"{c['case_id']} {c['check_name']}" for c in self.checks if not c["passed"]]

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def note(self) -> str:
        bad = self.problems
        return "all points checked" if not bad else f"{len(bad)} problem(s): " + "; ".join(bad[:5])


def solver_settings(base: BaseConfig) -> SolverSettings:
    """Solver settings from config/base.yaml (decision D10, CN-80)."""
    return SolverSettings(time_limit_s=base.time_limit_s, gap_rel=base.gap_rel, threads=base.threads, seed=base.seed,
                          name=base.solver)


def snapshot_rows(params: Mapping, resolved: Mapping[str, float], base: BaseConfig,
                  runs: Mapping[str, int]) -> list[dict]:
    """model.param_snapshot rows: every parameter (pointers with their resolved value where scalar) and the
    run configuration (CFG: solver settings, volume levels, source runs)."""
    rows = []
    for name, p in sorted(params.items()):
        if p.is_pointer:
            value = resolved.get(name)
            rows.append({"param_key": name, "value": None if value is None else float(value), "low": None,
                         "high": None, "unit": p.unit, "class": p.cls, "source": p.source, "is_pointer": True})
        else:
            rows.append({"param_key": name, "value": p.value, "low": p.low, "high": p.high, "unit": p.unit,
                         "class": p.cls, "source": p.source, "is_pointer": False})
    cfg = [("solver.time_limit_s", base.time_limit_s, "s", "config/base.yaml"),
           ("solver.gap_rel", base.gap_rel, "ratio", "config/base.yaml"),
           ("solver.threads", base.threads, "threads", "config/base.yaml"),
           ("solver.seed", base.seed, "seed", "config/base.yaml"),
           *[(f"volume_level.{lv.name}", lv.volume, "x design volume", "config/base.yaml") for lv in base.volume_levels],
           *[(f"source_run.{c}", r, "run_id", "latest PASS run") for c, r in sorted(runs.items())]]
    rows += [{"param_key": k, "value": float(v), "low": None, "high": None, "unit": u, "class": "CFG",
              "source": s, "is_pointer": False} for k, v, u, s in cfg]
    return rows


def find_switch_points(points: Sequence[Mapping]) -> list[dict]:
    """Where the opened-hub vector changes between consecutive solved points of a slice.

    A slice is the whole sweep, one fixed-cost multiplier of DM1 or one D of SW9 (stored in value_2).
    Points without a solution are skipped, so a switch spans the nearest solved neighbours.
    """
    slices: dict = {}
    for p in points:
        if p["status"] in SOLVED:
            key = p["value_2"] if p["value_2"] is not None else p["d_days"]
            slices.setdefault(key, []).append(p)
    out = []
    for key in sorted(slices, key=lambda k: (k is not None, k or 0)):
        pts = sorted(slices[key], key=lambda p: p["value"])
        for a, b in zip(pts, pts[1:]):
            if a["hub_vector"] != b["hub_vector"]:
                out.append({"sweep_id": a["sweep_id"], "seq": len(out) + 1,
                            "value_2": None if key is None else float(key), "from_value": a["value"],
                            "to_value": b["value"], "from_hubs": a["hub_vector"], "to_hubs": b["hub_vector"]})
    return out


def _cases(spec: SweepSpec, base: BaseConfig) -> list[tuple]:
    """(value, value_2, volume, overrides, lever) for every fixed grid point."""
    if spec.kind == "volume":
        return [(v, None, v, (), None) for v in spec.values]
    if spec.kind == "decision_map":
        return [(v, m, v, (), (spec.target, m)) for v in spec.values for m in spec.values_2]
    volume = base.level(spec.volume_level).volume
    if spec.kind == "parameter":
        return [(v, None, volume, ((spec.parameter, v),), None) for v in spec.values]
    if spec.kind == "multiplier":
        return [(v, None, volume, (), (spec.target, v)) for v in spec.values]
    raise ValueError(f"{spec.sweep_id}: no fixed grid for kind {spec.kind!r}")


class _Sweep:
    """Runs one sweep: builds (and caches) the data, solves, audits and records each point."""

    def __init__(self, spec: SweepSpec, build: Builder, settings: SolverSettings, out: SensitivityResult):
        self.spec, self.build, self.settings, self.out = spec, build, settings, out
        self.cache: dict = {}
        self.rows: list[dict] = []
        self.identity_done = False

    def data(self, volume: float, overrides: tuple) -> Built:
        key = (float(volume), overrides)
        if key not in self.cache:
            self.cache[key] = self.build(float(volume), dict(overrides))
        return self.cache[key]

    def identity(self, data: ModelData) -> None:
        """Identity 7 once per sweep, on the sweep's first unshocked data."""
        self.identity_done = True
        try:
            ok, detail = check_m0_identity(data, self.settings), None
        except SolutionCheckError as exc:
            ok, detail = False, str(exc)[:200]
        self.out.checks += check_table({"7_all_closed_equals_m0": ok}, "identity", f"{self.spec.sweep_id}#identity", detail)

    def point(self, value, value_2, volume, built: Built, data: ModelData | None, model: str = "M1",
              d_days: int | None = None, floor: tuple | None = None) -> SolveResult:
        no = len(self.rows) + 1
        note = built.note
        if not built.passed or data is None:
            result = SolveResult(model=model, status="Error")
            note = note or "inputs failed"
        else:
            if not self.identity_done:
                self.identity(built.data)
            result = solve_hub_network(data, service_floor=floor, settings=self.settings)
            if result.settings.get("hard_stop"):
                note = f"solver stopped at the wall-clock limit ({self.settings.time_limit_s + self.settings.hard_stop_grace_s:g} s)"
        k = compute_kpis(data, result) if data is not None else {c: None for c in POINT_METRICS}
        checks_ok = None
        if result.has_solution:
            try:
                checks = solution_checks(data, result)
            except SolutionCheckError as exc:
                checks, note = {"solution_checks_ran": False}, str(exc)[:200]
            checks_ok = all(checks.values())
            self.out.checks += check_table(checks, "sweep", f"{self.spec.sweep_id}#{no}")
        row = {"sweep_id": self.spec.sweep_id, "point_no": no, "parameter": self.spec.parameter,
               "value": float(value), "value_2": None if value_2 is None else float(value_2),
               "volume": float(volume), "model": model, "d_days": d_days, **status_fields(result),
               **{c: k[c] for c in POINT_METRICS}, "checks_passed": checks_ok, "note": note}
        self.rows.append(row)
        label = f" (D={d_days})" if d_days is not None else ("" if value_2 is None else f" x {value_2:g}")
        log.info("%s #%d %s=%g%s: %s %s %s", self.spec.sweep_id, no, self.spec.parameter, value, label,
                 result.status, "" if k["total_cost"] is None else f"R$ {k['total_cost']:,.0f}",
                 f"[{k['hub_vector']}]" if k["hub_vector"] is not None else "")
        return result

    def run(self, base: BaseConfig) -> list[dict]:
        spec = self.spec
        if spec.kind == "service_target":
            volume = base.level(spec.volume_level).volume
            built = self.data(volume, ())
            data = built.data if built.passed else None
            if data is None:
                for d in spec.d_values:
                    self.point(0.0, None, volume, built, None, model="M2", d_days=d)
                return self.rows
            status_quo = evaluate_status_quo(data)
            for d in spec.d_values:
                alpha = round(math.ceil(round(status_quo.service[d] / spec.step, 9)) * spec.step, 6)
                for _ in range(MAX_FRONTIER_POINTS):
                    if alpha > 1 + 1e-9:
                        break
                    result = self.point(alpha, None, volume, built, data, model="M2", d_days=d, floor=(d, alpha))
                    if not result.has_solution:
                        break
                    alpha = round(alpha + spec.step, 6)
            return self.rows
        for value, value_2, volume, overrides, lever in _cases(spec, base):
            built = self.data(volume, overrides)
            data = built.data
            if data is not None and built.passed and lever is not None:
                data = data.scaled(*lever)
            self.point(value, value_2, volume, built, data)
        return self.rows


def run_sweeps(specs: Sequence[SweepSpec], build: Builder, base: BaseConfig, snapshot: Sequence[dict] = (),
               settings: SolverSettings | None = None) -> SensitivityResult:
    """Run the given sweeps in order; return every point, check, switch point and the parameter snapshot."""
    settings = settings or solver_settings(base)
    out = SensitivityResult(sweeps=tuple(s.sweep_id for s in specs), snapshot=list(snapshot))
    start = time.perf_counter()
    for spec in specs:
        log.info("sweep %s (%s): %s", spec.sweep_id, spec.kind, spec.purpose)
        rows = _Sweep(spec, build, settings, out).run(base)
        offset = len(out.points)
        out.points += rows
        out.switches += find_switch_points(rows)
        log.info("sweep %s done: %d points", spec.sweep_id, len(out.points) - offset)
    out.seconds = time.perf_counter() - start
    return out


def network_builder(frames, values: Mapping[str, float], rent: float, transit_phi: float | None = None) -> Builder:
    """The real builder: step-13 inputs at a volume with parameter overrides, then ModelData (transit_phi: CN-83)."""
    from hubnet.network_inputs import build_inputs

    def build(volume: float, overrides: Mapping[str, float]) -> Built:
        ni = build_inputs(frames, {**values, **overrides}, rent, volume=volume, transit_phi=transit_phi)
        failed = [name for name, ok in ni.checks.items() if not ok]
        note = ("inputs failed: " + ", ".join(failed)) if failed else None
        return Built(ModelData.from_network_inputs(ni), not failed, note)
    return build


def sensitivity_summary(result: SensitivityResult) -> list[str]:
    """Lines printed by `hubnet sensitivity`: per sweep, points by status and every switch point."""
    lines = []
    for sid in result.sweeps:
        pts = [p for p in result.points if p["sweep_id"] == sid]
        counts = {}
        for p in pts:
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        lines.append(f"{sid}: {len(pts)} points (" + ", ".join(f"{s} {n}" for s, n in sorted(counts.items())) + ")")
        for s in (s for s in result.switches if s["sweep_id"] == sid):
            where = "" if s["value_2"] is None else f" [slice {s['value_2']:g}]"
            lines.append(f"  switch{where}: {s['from_value']:g} -> {s['to_value']:g}: "
                         f"[{s['from_hubs'] or 'no hub'}] -> [{s['to_hubs'] or 'no hub'}]")
    failed = sum(not c["passed"] for c in result.checks)
    lines.append(f"Checks: {len(result.checks) - failed} of {len(result.checks)} pass; "
                 f"{len(result.points)} points in {result.seconds:.0f} s")
    return lines
