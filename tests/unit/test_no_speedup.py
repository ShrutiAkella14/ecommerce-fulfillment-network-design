"""The CN-83 "no further speed-up" variant (Phase 10, step 18l), without a solver or a database: scenario and
sweep selection, the snapshot that labels the run, the like-for-like guard, the cost checks against the base
run, the SW9 frontier summary and the printed comparison."""
import dataclasses
import math
from pathlib import Path

import pytest

from hubnet import no_speedup as ns
from hubnet.config import load_base, load_scenarios, load_sensitivity, project_root
from hubnet.scenarios import ScenarioResult
from hubnet.sensitivity import SensitivityResult

ROOT = project_root(Path(__file__).parent)


@pytest.fixture(scope="module")
def specs():
    return load_scenarios(ROOT)


def _summary(sid, level, status="Optimal", cost=100.0, hubs=None, model="M1", **service):
    shares = {f"service_{d}": service.get(f"s{d}", 0.5) for d in (5, 7, 10, 14, 21)}
    return {"scenario_id": sid, "volume_level": level, "volume": 1.0 if level == "observed" else 100.0,
            "model": model, "status": status, "total_cost": cost if status in ns.SOLVED else None,
            "hub_vector": hubs, "delta_cost_pct": None, "note": None, **shares}


def _point(d, value, status="Optimal", cost=10.0, s=2, l=0):
    solved = status in ns.SOLVED
    return {"sweep_id": "SW9", "point_no": int(value * 100), "model": "M2", "d_days": d, "value": value, "status": status,
            "total_cost": cost if solved else None, "n_hubs_s": s if solved else None, "n_hubs_l": l if solved else None}


def test_selects_s00_s01_s08_in_file_order(specs):
    chosen = ns.select_scenarios(specs)
    assert list(chosen) == ["S00_status_quo", "S01_base", "S08_service_target"]
    assert chosen["S08_service_target"].comparator == "S01_base" and chosen["S01_base"].comparator == "S00_status_quo"


def test_selection_refuses_a_missing_or_outside_comparator(specs):
    with pytest.raises(ns.NoSpeedupError, match="has no S01_base"):
        ns.select_scenarios({k: v for k, v in specs.items() if k != "S01_base"})
    moved = {**specs, "S08_service_target": dataclasses.replace(specs["S08_service_target"], comparator="S07_partial_adoption_50")}
    with pytest.raises(ns.NoSpeedupError, match="compares with S07_partial_adoption_50"):
        ns.select_scenarios(moved)


def test_only_the_sw9_frontier_is_accepted():
    sweeps = load_sensitivity(ROOT)
    assert ns.check_sweep(sweeps["SW9"]) is sweeps["SW9"]
    with pytest.raises(ns.NoSpeedupError, match="needs the SW9"):
        ns.check_sweep(sweeps["SW2"])


def test_snapshot_labels_the_variant_and_refuses_a_clash():
    base = [{"param_key": "hub.dwell_hours", "value": 12.0, "low": 6.0, "high": 24.0, "unit": "h", "class": "ASM",
             "source": "x", "is_pointer": False}]
    rows = ns.variant_snapshot(base, -0.4054, -0.3200, {"scenarios": 615, "sensitivity": 616})
    got = {r["param_key"]: (r["value"], r["unit"], r["class"]) for r in rows}
    assert got["transit.design_trend_phi"] == (0.0, "phi", "CFG")
    assert got["transit.design_shift"] == (-0.32, "log days", "CFG")
    assert got["transit.design_shift_base"] == (-0.4054, "log days", "CFG")
    assert got["base_run.scenarios"] == (615.0, "run_id", "CFG") and got["base_run.sensitivity"][0] == 616.0
    assert got["hub.dwell_hours"] == (12.0, "h", "ASM") and len(rows) == 6
    with pytest.raises(ns.NoSpeedupError, match="already has transit.design_shift"):
        ns.variant_snapshot(rows[:1] + [{**rows[0], "param_key": "transit.design_shift"}], 0.0, 0.0, {})


def test_like_for_like_guard_lists_every_differing_setting():
    variant = [{"param_key": "a", "value": 1.0}, {"param_key": "b", "value": None}, {"param_key": "c", "value": 3.0},
               {"param_key": "transit.design_shift", "value": -0.32}]
    assert ns.snapshot_mismatches([{"param_key": "a", "value": 1.0}, {"param_key": "b", "value": None}], variant) == []
    base = [{"param_key": "a", "value": 1.0 + 1e-9}, {"param_key": "b", "value": 2.0}, {"param_key": "c", "value": None},
            {"param_key": "source_run.fit-transit", "value": 117.0}]
    assert ns.snapshot_mismatches(base, variant) == ["a", "b", "c", "source_run.fit-transit"]


def test_cost_checks_pass_only_when_cost_and_hubs_match_the_base_run():
    base = [_summary("S00_status_quo", "observed", model="M0"), _summary("S01_base", "scaled", cost=5.0, hubs="H_SP:S"),
            _summary("S08_service_target", "scaled", model="M2", cost=9.0)]
    same = [_summary("S00_status_quo", "observed", model="M0", cost=100.004),
            _summary("S01_base", "scaled", cost=5.0, hubs="H_SP:S"),
            _summary("S08_service_target", "scaled", model="M2", cost=50.0)]                    # S08 may differ
    rows = ns.cost_checks(same, base)
    assert [(r["case_id"], r["check_name"], r["passed"], r["case_kind"]) for r in rows] == [
        ("S00_status_quo@observed#cn83", ns.CHECK_NAME, True, "identity"),
        ("S01_base@scaled#cn83", ns.CHECK_NAME, True, "identity")]
    assert "cost 100.00 vs base 100.00 (+0.0040)" in rows[0]["detail"]
    off = [_summary("S00_status_quo", "observed", model="M0", cost=100.02),
           _summary("S01_base", "scaled", cost=5.0, hubs="H_RJ:S"),
           _summary("S01_base", "observed", status="Infeasible")]
    assert [r["passed"] for r in ns.cost_checks(off, base + [_summary("S01_base", "observed")])] == [False, False, False]
    assert ns.cost_checks([_summary("S01_base", "observed")], base)[0]["detail"] == "no base row"
    assert ns.cost_checks([], base)[0]["passed"] is False


def test_frontier_summary_per_horizon():
    pts = [_point(10, 0.72, cost=1.0), _point(10, 0.70, cost=0.5, s=1), _point(10, 0.73, status="Infeasible"),
           _point(5, 0.25, cost=3.0)]
    f = ns.frontier(pts, 10)
    assert f == {"d": 10, "points": 3, "feasible": 2, "first_floor": 0.70, "last_floor": 0.72, "cost": 1.0, "hubs": 2,
                 "first_infeasible": 0.73}
    assert ns.frontier(pts, 5)["first_infeasible"] is None and ns.frontier(pts, 7)["last_floor"] is None


def _result(checks_ok=True, s08_status="Optimal"):
    summary = [_summary("S00_status_quo", "scaled", model="M0", cost=187.0, s10=0.69),
               _summary("S01_base", "scaled", cost=175.0, hubs="H_SP:S", s10=0.70),
               {**_summary("S08_service_target", "scaled", model="M2", status=s08_status, cost=196.0, hubs="H_SP:S,H_RJ:S",
                           s10=0.75), "delta_cost_pct": 0.12 if s08_status == "Optimal" else None,
                "note": "service floor: share within 10 days >= 0.750000"}]
    scen = ScenarioResult(summary=summary, seconds=3.0)
    sweep = SensitivityResult(sweeps=("SW9",), points=[_point(10, 0.69), _point(10, 0.70, status="Infeasible")], seconds=2.0)
    checks = ns.cost_checks(summary, [_summary("S00_status_quo", "scaled", model="M0", cost=187.0),
                                      _summary("S01_base", "scaled", cost=175.0 if checks_ok else 1.0, hubs="H_SP:S")])
    return ns.VariantResult(scenarios=scen, sweep=sweep, checks=checks, shifts=(-0.405434, -0.319968))


def test_result_fails_on_a_cost_check_but_not_on_an_infeasible_service_target():
    assert _result().passed and _result().note == "all cases checked"
    assert _result(s08_status="Infeasible").passed                        # a target nobody can meet is a result
    bad = _result(checks_ok=False)
    assert not bad.passed and "S01_base@scaled#cn83 cost_and_hubs_equal_base_run" in bad.note
    assert len(bad.all_checks) == 2


def test_comparison_lines():
    base_summary = [_summary("S00_status_quo", "scaled", model="M0", cost=187.0, s10=0.7213),
                    _summary("S01_base", "scaled", cost=175.0, hubs="H_SP:S", s10=0.7070),
                    {**_summary("S08_service_target", "scaled", model="M2", cost=195.96, hubs="H_SP:S"),
                     "delta_cost_pct": 0.118}]
    base_points = [_point(10, 0.69), _point(10, 0.77, cost=248.6, s=17), _point(10, 0.78, status="Infeasible")]
    lines = ns.comparison_lines(_result(), base_summary, base_points + [_point(5, 0.27, status="Infeasible")],
                                {"scenarios": 615, "sensitivity": 616})
    text = "\n".join(lines)
    assert lines[0] == ("Design transit shift (log): base -0.405434 -> variant -0.319968 (phi 0); "
                        f"design transit days x {math.exp(0.085466):.4f} vs base")
    assert "Base runs: scenarios 615, sensitivity 616" in text and "scaled (V = 100):" in text
    assert "10 d 72.13% -> 69.00%" in text                                 # S00, D = 10: base -> variant
    assert "cost R$ 195.96 -> R$ 196.00; vs S01 +11.80% -> +12.00%; hubs [H_SP:S] -> [H_SP:S,H_RJ:S]" in text
    assert "    - -> service floor: share within 10 days >= 0.750000" in text     # the base row here has no note
    assert ("D = 10: 3/2 -> 2/1; last 77.00% -> 69.00%; R$ 248.60 (17 hubs) -> R$ 10.00 (2 hubs); "
            "infeasible 78.00% -> 70.00%") in text
    assert "cn83 S01_base@scaled#cn83: PASS" in text
    assert "D =  5" not in text                                          # horizons come from the variant's points
    assert lines[-1] == "Checks: 2 of 2 pass; 3 cases and 2 points in 5 s"


def test_run_variant_runs_the_subset_then_sw9_then_checks(specs, monkeypatch):
    import hubnet.scenarios as sc
    import hubnet.sensitivity as se

    seen = {}
    summary = [_summary("S00_status_quo", "observed", model="M0"), _summary("S01_base", "observed")]

    def fake_scenarios(chosen, build, base, snapshot, settings=None, robustness=()):
        seen["scenarios"] = (list(chosen), build, list(snapshot), robustness)
        return ScenarioResult(summary=summary)

    def fake_sweeps(sweeps, build, base, snapshot=(), settings=None):
        seen["sweeps"] = ([s.sweep_id for s in sweeps], build, snapshot)
        return SensitivityResult(sweeps=("SW9",))

    monkeypatch.setattr(sc, "run_scenarios", fake_scenarios)
    monkeypatch.setattr(se, "run_sweeps", fake_sweeps)
    snap = [{"param_key": "x", "value": 1.0}]
    out = ns.run_variant(specs, load_sensitivity(ROOT)["SW9"], "scen-build", "sweep-build", load_base(ROOT), snap,
                         summary, (-0.4, -0.3))
    assert seen["scenarios"] == (["S00_status_quo", "S01_base", "S08_service_target"], "scen-build", snap, ())
    assert seen["sweeps"] == (["SW9"], "sweep-build", ())
    assert out.passed and [c["passed"] for c in out.checks] == [True, True] and out.snapshot == snap
