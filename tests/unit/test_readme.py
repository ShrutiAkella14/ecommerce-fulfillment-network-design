"""README numbers (Phase 13): every result quoted in README.md is recomputed from the committed export in
outputs/tables, so the front page cannot drift from the published results. No database needed."""
import pandas as pd

from hubnet.config import project_root
from hubnet.figures import load_tables

ROOT = project_root()
SOLVED = ("Optimal", "Feasible")
S01_HUBS = "H_BA:S,H_MG:S,H_RJ:S,H_SP:S"


def T(name):
    return load_tables(ROOT / "outputs", [name])[name]


def scen(run, sid, level):
    s = T("model_scenario_summary")
    return s[(s.run_id == run) & (s.scenario_id == sid) & (s.volume_level == level)].iloc[0]


def stable(run, sweep):
    p = T("model_sensitivity_point")
    g = p[(p.run_id == run) & (p.sweep_id == sweep)].sort_values("value")
    hit = g[(g.status == "Optimal") & (g.hub_vector == S01_HUBS)].value
    return f"{hit.min():g}", f"{hit.max():g}"


def ceiling(run):
    p = T("model_sensitivity_point")
    g = p[(p.run_id == run) & (p.sweep_id == "SW9") & (p.d_days == 10) & p.status.isin(SOLVED)]
    return f"{g.value.max():.0%}"


def readme_numbers():
    s00, s01, s07 = (scen(615, s, "scaled") for s in ("S00_status_quo", "S01_base", "S07_partial_adoption_50"))
    sw = T("model_switch_point")
    first = sw[(sw.run_id == 614) & (sw.sweep_id == "SW1") & sw.from_hubs.isna()].iloc[0]
    assert first.to_hubs == "H_MG:S,H_RJ:S"
    s08 = sorted(scen(r, "S08_service_target", "scaled").delta_cost / 1e6 for r in (615, 858))
    ev = T("model_freight_fit_eval").query("group_key == 'all'").set_index("model")["mae"]
    fc = T("model_forecast_summary").set_index("series").loc["ALL"]
    o00, o01 = scen(615, "S00_status_quo", "observed"), scen(615, "S01_base", "observed")
    assert abs(o00.total_cost - o01.total_cost) < 1e-3 and pd.isna(o01.hub_vector)
    for sid in ("S02_demand_low", "S03_demand_high", "S05_linehaul_rate_up_20"):
        assert scen(615, sid, "scaled").hub_vector == S01_HUBS
    sw2, sw5 = stable(616, "SW2"), stable(616, "SW5")
    return {"cost 1x": f"R$ {o00.total_cost / 1e6:.2f} M", "sw1 from": f"{first.from_value:g}", "sw1 to": f"{first.to_value:g}",
            "saving": f"R$ {-s01.delta_cost / 1e6:.2f} M", "saving pct": f"{-s01.delta_cost_pct:.1%}",
            "hub share": f"{s01.hub_share_shipments:.1%}", "sw2 lo": sw2[0], "sw2 hi": sw2[1], "sw5 lo": sw5[0], "sw5 hi": sw5[1],
            "s07 kept": f"R$ {(s00.total_cost - s07.total_cost) / 1e6:.2f} M",
            "s08 range": f"R$ {s08[0]:.1f}–{s08[1]:.1f} M", "ceil 616": ceiling(616), "ceil 858": ceiling(858),
            "fm1": f"{ev['FM1']:.2f}", "b0": f"{ev['B0']:.2f}", "growth": f"{(fc.g_central - 1) * 100:.1f}%"}


def test_readme_results_match_the_export():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    n = readme_numbers()
    expected = [f"{n['cost 1x']} a year either way", f"between {n['sw1 from']}× and {n['sw1 to']}×",
                f"{n['saving']} a year ({n['saving pct']}); {n['hub share']} of shipments",
                f"from {n['sw2 lo']}× to {n['sw2 hi']}×", f"parcel rates {n['sw5 lo']}×–{n['sw5 hi']}×",
                f"just {n['s07 kept']} of the saving", f"costs {n['s08 range']} a year more",
                f"about {n['ceil 616']} within 10 days", f"({n['ceil 858']} if deliveries",
                f"R$ {n['fm1']} per parcel against R$ {n['b0']}", f"demand {n['growth']} above the base year"]
    missing = [e for e in expected if e not in text]
    assert not missing, missing
