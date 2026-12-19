"""Scenario, KPI and assumption documents (Phase 13, spec Sec. 21 step 21: "each number traced").

Every table in docs/scenario_design.md and docs/assumptions_ledger.md is rebuilt here from config/ and the
committed export in outputs/tables and must equal the document text. docs/kpi_dictionary.md names a table and
column for each KPI: each must exist in the export, and the KPI formulas are checked on the exported rows.
No database needed."""
import json

import pandas as pd
import pytest
import yaml

from hubnet.config import project_root
from hubnet.figures import load_tables

ROOT = project_root()
SOLVED = ("Optimal", "Feasible")
SCENARIO_RUN, SWEEP_RUN, VOLUME_RUN, NOSPEED_RUN, INPUT_RUN = 615, 616, 614, 858, 883
S01_HUBS = "H_BA:S,H_MG:S,H_RJ:S,H_SP:S"
TABLES = ["model_scenario_summary", "model_scenario_kpi", "model_scenario_hub", "model_switch_point",
          "model_sensitivity_point", "model_param_snapshot", "model_network_input", "model_network_hub",
          "model_solution_check"]


def T(name):
    return load_tables(ROOT / "outputs", [name])[name]


def cfg(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def doc_table(path, header):
    """The pipe table whose header line starts with `header`, as text."""
    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(header))
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return "\n".join(lines[start:end])


def md(header, rows):
    cols = header.count("|") - 1
    return "\n".join([header, "|" + "---|" * cols] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def scen(run, sid, level):
    s = T("model_scenario_summary")
    r = s[(s.run_id == run) & (s.scenario_id == sid) & (s.volume_level == level)]
    assert len(r) == 1, (run, sid, level)
    return r.iloc[0]


# ---- docs/scenario_design.md ----

def _change(ch):
    (k, v), = ch.items()
    return {"hubs_allowed": lambda: "hubs allowed",
            "growth_case": lambda: f"demand growth at the {v} end of the forecast band",
            "parcel_freight_multiplier": lambda: f"parcel freight (direct and last leg) × {v:g}",
            "trip_cost_multiplier": lambda: f"truck trip cost × {v:g}",
            "close_busiest_hub": lambda: "the S01 hub with the highest throughput closed, other S01 hubs held",
            "adoption": lambda: f"at most {v:.0%} of each flow may use a hub",
            "service_target": lambda: f"{v['delta'] * 100:g} points more shipments within {v['d_days']} days than S01",
            "network.departures_per_week": lambda: f"{v} truck departures a week (every working day)"}[k]()


def scenario_def_table():
    rows = [(sid, s["model"], s.get("comparator", "—"), _change(s["change"]) if "change" in s else "none: every flow ships direct")
            for sid, s in cfg("scenarios.yaml")["scenarios"].items()]
    return md("| Scenario | Model | Compared with | The one change |", rows)


def scenario_result_table():
    rows = []
    for sid in cfg("scenarios.yaml")["scenarios"]:
        o, x = scen(SCENARIO_RUN, sid, "observed"), scen(SCENARIO_RUN, sid, "scaled")
        cost = lambda r: f"{r.total_cost / 1e6:.2f}" if r.status in SOLVED else r.status
        chg = lambda r: "—" if pd.isna(r.delta_cost) else f"{r.delta_cost / 1e6:+.2f}".replace("-", "−")
        rows.append((sid, cost(o), chg(o), cost(x), chg(x), int(x.n_hubs_s + x.n_hubs_l),
                     f"{x.hub_share_shipments:.1%}", f"{x.service_10:.1%}"))
    return md("| Scenario | 1×: cost, R$ M | Change | 100×: cost, R$ M | Change | Hubs | Shipments via a hub | Within 10 days |", rows)


SWEEP_TARGET = {"hub_fixed_cost": "hub fixed cost (rent, occupancy add-on, fixed staff) × multiplier",
                "trip_cost": "truck trip cost × multiplier",
                "parcel_freight": "parcel freight, direct and last leg × multiplier",
                "parcel_cost": "first-mile and hub handling cost per parcel × multiplier"}


def sweep_table():
    rows = []
    for k, v in cfg("sensitivity.yaml")["sweeps"].items():
        g = v.get("grid")
        grid = (f"{g['start']:g} to {g['stop']:g}, step {g['step']:g}" if isinstance(g, dict)
                else ", ".join(f"{x:g}" for x in g) if isinstance(g, list) else "")
        what = {"volume": lambda: "volume (× design-year volume)",
                "multiplier": lambda: SWEEP_TARGET[v.get("target", "")],
                "parameter": lambda: f"`{v.get('parameter')}`",
                "service_target": lambda: "M2 service floor: share within D days",
                "decision_map": lambda: "volume and hub fixed cost together"}[v["kind"]]()
        if v["kind"] == "service_target":
            grid = "today's share up to the first infeasible share, step 0.01, for D = 5, 7, 10, 14, 21"
        if v["kind"] == "decision_map":
            grid = "SW1 volumes × fixed cost " + ", ".join(f"{x:g}" for x in v["grid_2"])
        level = "the grid" if k in ("SW1", "DM1") else "100×"
        rows.append((k, what, grid, level, v["purpose"]))
    return md("| Sweep | What changes | Values tested | Volume | Question |", rows)


STABLE_LABEL = {"SW1": "Volume (× design-year volume)", "SW2": "Hub fixed cost (× base)", "SW3": "Truck trip cost (× base)",
                "SW4": "Truck load factor", "SW5": "Parcel freight (× base)", "SW6": "Departures per week",
                "SW7": "First mile + hub handling (× base)", "SW8": "Road circuity"}


def stable_ranges():
    p = T("model_sensitivity_point")
    out = {}
    for sw in STABLE_LABEL:
        g = p[(p.run_id == (VOLUME_RUN if sw == "SW1" else SWEEP_RUN)) & (p.sweep_id == sw)].sort_values("value")
        hit = ((g.status == "Optimal") & (g.hub_vector == S01_HUBS)).to_numpy()
        idx = [i for i, h in enumerate(hit) if h]
        assert idx and all(hit[idx[0]: idx[-1] + 1]), f"{sw}: S01 hubs not one unbroken range"
        out[sw] = (g.value.iloc[idx[0]], g.value.iloc[idx[-1]], len(idx), len(g),
                   idx[0] == 0, idx[-1] == len(g) - 1)
    return out


def stable_table():
    rows = []
    for sw, (lo, hi, n, tested, at_lo, at_hi) in stable_ranges().items():
        edge = " and ".join(e for e, f in (("low", at_lo), ("high", at_hi)) if f)
        rows.append((sw, STABLE_LABEL[sw], f"{lo:g}", f"{hi:g}", f"{n} of {tested}", f"{edge} end" if edge else "—"))
    return md("| Sweep | Input | S01 hubs optimal from | to | Points | Range stops at the grid's |", rows)


def breakeven_table():
    sw = T("model_switch_point")
    sw = sw[((sw.run_id == VOLUME_RUN) & (sw.sweep_id == "SW1")) | ((sw.run_id == SWEEP_RUN) & (sw.sweep_id == "DM1"))]
    rows = []
    for _, r in sw.sort_values(["value_2", "sweep_id", "seq"], na_position="first").iterrows():
        rows.append(("× 1 (SW1)" if r.sweep_id == "SW1" else f"× {r.value_2:g} (DM1)", f"{r.from_value:g}× → {r.to_value:g}×",
                     r.from_hubs if isinstance(r.from_hubs, str) else "none", r.to_hubs))
    return md("| Hub fixed cost | Volume step | Hubs before | Hubs after |", rows)


def ceiling(run, d):
    p = T("model_sensitivity_point")
    g = p[(p.run_id == run) & (p.sweep_id == "SW9") & (p.d_days == d)]
    return g[g.status.isin(SOLVED)].value.max(), g[~g.status.isin(SOLVED)].value.min()


def ceiling_table():
    s00 = scen(SCENARIO_RUN, "S00_status_quo", "scaled")
    rows = []
    for d in (5, 7, 10, 14, 21):
        (a, a_inf), (b, b_inf) = ceiling(SWEEP_RUN, d), ceiling(NOSPEED_RUN, d)
        assert round(a_inf - a, 6) == 0.01 and round(b_inf - b, 6) == 0.01
        rows.append((d, f"{s00[f'service_{d}']:.1%}", f"{a:.0%}", f"{b:.0%}"))
    return md("| Within D days | Today (S00, model) | Highest share any network reaches | Same, no further speed-up |", rows)


def nospeedup_table():
    k = T("model_scenario_kpi")
    rows = []
    for sid in ("S00_status_quo", "S01_base", "S08_service_target"):
        a, b = scen(SCENARIO_RUN, sid, "scaled"), scen(NOSPEED_RUN, sid, "scaled")
        ka, kb = [k[(k.source_run_id == r) & (k.scenario_id == sid) & (k.volume_level == "scaled")].iloc[0]
                  for r in (SCENARIO_RUN, NOSPEED_RUN)]
        rows.append((sid, f"{a.total_cost / 1e6:.2f} / {b.total_cost / 1e6:.2f}",
                     f"{int(a.n_hubs_s + a.n_hubs_l)} / {int(b.n_hubs_s + b.n_hubs_l)}",
                     f"{a.service_10:.1%} / {b.service_10:.1%}", f"{ka.mean_lead_days:.2f} / {kb.mean_lead_days:.2f}"))
    return md("| Case at 100× | Cost, R$ M | Hubs | Within 10 days | Mean days, purchase to delivery |", rows)


def frontier_point(run, d, value):
    p = T("model_sensitivity_point")
    r = p[(p.run_id == run) & (p.sweep_id == "SW9") & (p.d_days == d) & ((p.value - value).abs() < 1e-9)]
    assert len(r) == 1
    return r.iloc[0]


def scenario_numbers():
    s00o, s01o, s08o = (scen(SCENARIO_RUN, s, "observed") for s in ("S00_status_quo", "S01_base", "S08_service_target"))
    s00, s01, s07, s08 = (scen(SCENARIO_RUN, s, "scaled") for s in
                          ("S00_status_quo", "S01_base", "S07_partial_adoption_50", "S08_service_target"))
    hub = T("model_scenario_hub")
    h = hub[hub.run_id == SCENARIO_RUN]
    sp = h[(h.scenario_id == "S01_base") & (h.volume_level == "scaled") & (h.hub_id == "H_SP")].iloc[0]
    checks = T("model_solution_check")
    c = checks[checks.run_id == SCENARIO_RUN]
    rob = c[c.case_kind == "robustness"]
    rob_pct = rob.detail.str.extract(r"\(([+-]\d+\.\d+)%\)")[0].astype(float)
    w = [frontier_point(NOSPEED_RUN, 14, v) for v in (0.90, 0.91)]
    f10 = [frontier_point(SWEEP_RUN, 10, v).total_cost / 1e6 for v in (0.75, 0.76, 0.77)]
    return {
        "observed cost": f"R$ {s00o.total_cost / 1e6:.2f} M", "s01 equals s00 at 1x": abs(s01o.delta_cost) < 1e-3,
        "saving": f"R$ {-s01.delta_cost / 1e6:.2f} M", "saving pct": f"{-s01.delta_cost_pct:.1%}",
        "hub share": f"{s01.hub_share_shipments:.1%}",
        "cost per shipment": f"R$ {s01.cost_per_shipment:.2f} instead of R$ {s00.cost_per_shipment:.2f}",
        "s08 at 1x": f"R$ {s08o.total_cost / 1e6:.2f} M", "s08 ratio": f"{s08o.total_cost / s00o.total_cost:.1f}×",
        "s08 1x max use": f"{h[(h.scenario_id == 'S08_service_target') & (h.volume_level == 'observed')].utilization.max():.1%}",
        "sp parcels": f"{sp.throughput_parcels / 1e6:.2f} million", "sp use": f"{sp.utilization:.0%}",
        "s07 kept": f"R$ {(s00.total_cost - s07.total_cost) / 1e6:.2f} M",
        "s08 pct": f"{s08.delta_cost_pct:.1%}",
        "max hub use": f"{h[h.volume_level == 'scaled'].utilization.max():.1%}",
        "checks": f"{int(c.passed.sum())} of {len(c)}",
        "robust worst": f"{rob_pct.min():+.3f}%".replace("-", "−"), "robust ok": bool(rob.passed.all()) and len(rob) == 4,
        "frontier 10": " → ".join(f"R$ {x:.1f} M" for x in f10),
        "wall": f"R$ {w[1].total_cost / 1e6:.1f} M", "wall before": f"R$ {w[0].total_cost / 1e6:.1f} M",
        "wall hubs": int(w[0].n_hubs_s + w[0].n_hubs_l) if w[0].n_hubs_s + w[0].n_hubs_l == w[1].n_hubs_s + w[1].n_hubs_l else None,
        "wall truck": f"R$ {w[0].linehaul_cost / 1e6:.1f} M to R$ {w[1].linehaul_cost / 1e6:.1f} M",
    }


# ---- docs/assumptions_ledger.md ----

TESTED_BY = {
    "firstmile.axles": "SW7", "firstmile.parcels_per_route": "SW7", "firstmile.route_km_per_day": "SW7",
    "hub.area_m2_s": "SW2", "hub.area_m2_l": "SW2", "hub.rent": "SW2, DM1", "hub.occupancy_addon_share": "SW2",
    "hub.fixed_staff_fte_s": "SW2", "hub.fixed_staff_fte_l": "SW2", "hub.handling_parcels_per_worker_day": "SW7",
    "hub.throughput_parcels_per_m2_day": "not swept (capacity)", "hub.operating_days_per_year": "not swept (capacity)",
    "hub.dwell_hours": "not swept (hub-route days)",
    "labor.minimum_wage_brl_month": "SW2, SW7", "labor.wage_to_minimum_ratio": "SW2, SW7",
    "labor.employer_charge_rate": "SW2, SW7", "labor.workdays_per_month": "SW7",
    "linehaul.axles": "SW3", "linehaul.tariff": "SW3, S05", "linehaul.empty_return_share": "SW3",
    "linehaul.trailer_volume_m3": "SW4", "linehaul.load_factor": "SW4", "linehaul.circuity": "SW8",
    "linehaul.speed_kmh": "not swept (hub-route days)", "linehaul.driving_hours_per_day": "not swept (hub-route days)",
    "parcel.cubic_divisor_cm3_per_kg": "fixed (Correios rule)", "network.departures_per_week": "SW6, S09",
    "network.l_max_km": "pruning check", "network.rho": "pruning check",
    "network.candidate_threshold_share": "candidate check",
}


def _num(x):
    return "" if pd.isna(x) else f"{x:,.6g}"


def param_table():
    p = T("model_param_snapshot")
    p = p[(p.run_id == INPUT_RUN) & p["class"].isin(["ASM", "EXT"])].sort_values("param_key")
    src = cfg("parameters.yaml")["parameters"]
    assert set(p.param_key) == set(TESTED_BY) == set(src) - {"linehaul.beyond_table"}
    rows = []
    for _, r in p.iterrows():
        value = (_num(r.value) if not r.is_pointer else
                 "table" if pd.isna(r.value) else f"{_num(r.value)} (national)")
        rows.append((f"`{r.param_key}`", r["class"], value, _num(r.low), _num(r.high), r.unit, TESTED_BY[r.param_key],
                     src[r.param_key]["source"]))
    return md("| Parameter | Class | Value | Low | High | Unit | Tested by | Source or reason |", rows)


def derived_table():
    n = T("model_network_input").iloc[0]
    h = T("model_network_hub").drop_duplicates("size").set_index("size")
    rows = [("Small hub (S): fixed cost a year", f"R$ {h.loc['S', 'fixed_cost']:,.0f}",
             f"{h.loc['S', 'area_m2']:,.0f} m²; capacity {h.loc['S', 'capacity_parcels']:,.0f} parcels a year"),
            ("Large hub (L): fixed cost a year", f"R$ {h.loc['L', 'fixed_cost']:,.0f}",
             f"{h.loc['L', 'area_m2']:,.0f} m²; capacity {h.loc['L', 'capacity_parcels']:,.0f} parcels a year"),
            ("Hub handling per parcel", f"R$ {n.handling_per_parcel:.2f}", "one loaded worker-day ÷ parcels per worker-day"),
            ("First mile per parcel", f"R$ {n.first_mile_per_parcel:.2f}", "one ANTT-priced collection route ÷ parcels per route"),
            ("Truck payload", f"{n.truck_payload_kg:,.0f} billable kg", "trailer volume ÷ cubic divisor; load factor applied on top"),
            ("Minimum trips on an active truck lane", f"{n.min_trips_per_year:,.0f} a year", "departures a week × 52"),
            ("Candidate hubs", f"{int(n.n_hubs)}", "top customer city of each state that receives at least 0.5% of base-year kg")]
    return md("| Derived input | Value | How it is built |", rows)


# ---- tests ----

@pytest.mark.parametrize("path, header, build", [
    ("docs/scenario_design.md", "| Scenario | Model |", scenario_def_table),
    ("docs/scenario_design.md", "| Scenario | 1×: cost", scenario_result_table),
    ("docs/scenario_design.md", "| Sweep | What changes |", sweep_table),
    ("docs/scenario_design.md", "| Sweep | Input |", stable_table),
    ("docs/scenario_design.md", "| Hub fixed cost |", breakeven_table),
    ("docs/scenario_design.md", "| Within D days |", ceiling_table),
    ("docs/scenario_design.md", "| Case at 100× |", nospeedup_table),
    ("docs/assumptions_ledger.md", "| Parameter | Class |", param_table),
    ("docs/assumptions_ledger.md", "| Derived input |", derived_table),
])
def test_doc_tables_match_config_and_export(path, header, build):
    assert doc_table(path, header) == build()


def test_scenario_design_numbers():
    text = (ROOT / "docs/scenario_design.md").read_text(encoding="utf-8")
    nums = scenario_numbers()
    assert nums.pop("s01 equals s00 at 1x") and nums.pop("robust ok") and nums["wall hubs"]
    for key, value in nums.items():
        assert str(value) in text, (key, value)


KPI_REF = r"`(mart_[a-z_]+|model_[a-z_]+)\.([a-z0-9_]+)`"


def test_kpi_dictionary_points_at_real_columns():
    import re
    manifest = json.loads((ROOT / "outputs" / "run_manifest.json").read_text(encoding="utf-8"))
    cols = {t["file"].removesuffix(".csv"): set(t["columns"]) for t in manifest["tables"]}
    refs = re.findall(KPI_REF, (ROOT / "docs/kpi_dictionary.md").read_text(encoding="utf-8"))
    assert len(refs) >= 30
    missing = [f"{t}.{c}" for t, c in refs if c not in cols.get(t, set())]
    assert not missing, missing


def test_kpi_formulas_hold_on_the_export():
    s = T("model_scenario_summary")
    s = s[s.status.isin(SOLVED)]
    parts = s[["direct_cost", "last_leg_cost", "first_mile_handling_cost", "linehaul_cost", "fixed_cost"]].sum(axis=1)
    assert ((parts - s.total_cost).abs() <= 1e-6 * s.total_cost).all()
    assert ((s.cost_per_shipment - s.total_cost / s.shipments).abs() < 1e-6).all()
    assert ((s.cost_per_kg - s.total_cost / s.billable_kg).abs() < 1e-6).all()
    comp = s.merge(s, left_on=["run_id", "volume_level", "comparator_id"], right_on=["run_id", "volume_level", "scenario_id"],
                   suffixes=("", "_c"))
    assert len(comp) > 0
    assert ((comp.delta_cost - (comp.total_cost - comp.total_cost_c)).abs() < 1e-3).all()
    assert ((comp.delta_cost_pct - comp.delta_cost / comp.total_cost_c).abs() < 1e-9).all()
    k = T("model_scenario_kpi")
    assert ((k.avg_haul_km - k.tonne_km * 1000 / k.actual_kg).abs() < 1e-6).all()
    h = T("model_scenario_hub")
    assert ((h.utilization - h.throughput_parcels / h.capacity_parcels).abs() < 1e-9).all()
    lanes = load_tables(ROOT / "outputs", ["mart_lane_state_base_year"])["mart_lane_state_base_year"]
    pct = (lanes.freight_paid / lanes.item_value * 100).round(2)
    assert ((lanes.freight_pct_value - pct).abs() <= 0.006).all()
    share = (lanes.freight_paid / lanes.freight_paid.sum() * 100)
    assert ((lanes.spend_share_pct - share).abs() <= 0.006).all()


def ipca_gaps():
    """Gap of Jan 2018 (minimum wage) and Jun-Jul 2018 (freight level) prices to the base-year IPCA average."""
    import re
    sql = (ROOT / "sql/30_ref/32_ref_price_index.sql").read_text(encoding="utf-8")
    ipca = {m: float(x) for m, x in re.findall(r"\('(\d{4}-\d{2})-01', ([\d.]+)\)", sql)}
    base = [v for m, v in ipca.items() if "2017-08" <= m <= "2018-07"]
    assert len(base) == 12
    b = sum(base) / 12
    return abs(ipca["2018-01"] / b - 1), (ipca["2018-06"] + ipca["2018-07"]) / 2 / b - 1


def test_assumptions_ledger_numbers():
    text = (ROOT / "docs/assumptions_ledger.md").read_text(encoding="utf-8")
    wage, freight = ipca_gaps()
    h = T("model_scenario_hub")
    nums = {"wage gap": f"{wage:.1%}", "freight gap": f"{freight:.1%}",
            "max hub use": f"{h[h.volume_level == 'scaled'].utilization.max():.1%}",
            "flows": f"{int(T('model_network_input').n_commodities.iloc[0]):,}"}
    for key, value in nums.items():
        assert value in text, (key, value)


def test_s08_cost_split_at_design_volume():
    r = scen(SCENARIO_RUN, "S08_service_target", "observed")
    text = (ROOT / "docs/scenario_design.md").read_text(encoding="utf-8")
    assert f"hubs (R$ {r.fixed_cost / 1e6:.2f} M)" in text and f"lanes (R$ {r.linehaul_cost / 1e6:.2f} M)" in text
    assert int(r.n_hubs_s + r.n_hubs_l) == 7


def limitations_numbers():
    lo, hi = stable_ranges()["SW5"][:2]
    h = T("model_scenario_hub")
    return {"sw5 lo": f"{lo:g}", "sw5 hi": f"{hi:g}",
            "ceil 616": f"{ceiling(SWEEP_RUN, 10)[0]:.0%}", "ceil 858": f"{ceiling(NOSPEED_RUN, 10)[0]:.0%}",
            "max hub use": f"{h[h.volume_level == 'scaled'].utilization.max():.1%}",
            "freight gap": f"{ipca_gaps()[1]:.1%}"}


def test_limitations_numbers():
    text = (ROOT / "docs/limitations.md").read_text(encoding="utf-8")
    n = limitations_numbers()
    assert f"between {n['sw5 lo']}× and {n['sw5 hi']}×" in text
    assert f"falls from {n['ceil 616']} to\n  {n['ceil 858']}" in text or f"falls from {n['ceil 616']} to {n['ceil 858']}" in text
    assert f"(highest use {n['max hub use']})" in text and f"{n['freight gap']} higher" in text
