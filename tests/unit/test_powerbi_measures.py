"""powerbi/measures.md against the committed export (Phase 12). The 8 reconciled measures' Power BI and SQL values,
the 14 page measures' values (P11-P14: the Phase 12b explorers) and the "where the recommendation holds" table
written in the doc must equal what outputs/tables gives, so the doc can't drift from the published results.
No database needed."""
import re

import pytest

from hubnet.config import project_root
from hubnet.figures import frontier_points, load_tables

ROOT = project_root()
DOC = ROOT / "powerbi" / "measures.md"
ROW = re.compile(r"^\| (\d) \| ([^|]+?) \| (Scenario|Modeled) \| ([\d.]+) \| ([\d.]+) \|", re.M)
PAGE_ROW = re.compile(r"^\| P(\d+) \| ([^|]+?) \| (Scenario|Modeled|Observed) \| ([\d.]+) \|", re.M)
HOLDS_ROW = re.compile(r"^\| (SW\d) \| ([^|]+?) \| ([\d.]+) \| ([\d.]+) \| (\d+) \| (\d+) \|$", re.M)
SOLVED = ("Optimal", "Feasible")


@pytest.fixture(scope="module")
def doc_rows():
    rows = {int(m[1]): (m[2], float(m[4]), float(m[5])) for m in ROW.finditer(DOC.read_text(encoding="utf-8"))}
    assert sorted(rows) == list(range(1, 9))
    return rows


@pytest.fixture(scope="module")
def expected():
    t = load_tables(ROOT / "outputs", ["model_scenario_summary", "model_scenario_kpi", "model_freight_fit_eval",
                                       "model_run"])
    runs = t["model_run"]
    scen_run = int(runs.loc[runs["command"] == "scenarios", "run_id"].iloc[0])
    s = t["model_scenario_summary"]
    pick = lambda sid: s[(s["run_id"] == scen_run) & (s["scenario_id"] == sid) & (s["volume_level"] == "scaled")]
    s01, s00 = pick("S01_base"), pick("S00_status_quo")
    assert len(s01) == 1 and len(s00) == 1
    s01, s00 = s01.iloc[0], s00.iloc[0]
    k = t["model_scenario_kpi"]
    k29 = k[(k["source_run_id"] == scen_run) & (k["scenario_id"] == "S01_base") & (k["volume_level"] == "scaled")]
    f = t["model_freight_fit_eval"]
    mae = f[(f["model"] == "FM1") & (f["group_key"] == "all")]
    assert len(k29) == 1 and len(mae) == 1
    c01, c00 = s01["total_cost"] / 1e6, s00["total_cost"] / 1e6
    return {1: c01, 2: c00, 3: c00 - c01, 4: (c00 - c01) / c00, 5: s01["hub_share_shipments"],
            6: s01["n_hubs_s"] + s01["n_hubs_l"], 7: k29["mean_lead_days"].iloc[0], 8: mae["mae"].iloc[0]}


@pytest.mark.parametrize("n", range(1, 9))
def test_documented_values_match_the_export(doc_rows, expected, n):
    name, power_bi, sql = doc_rows[n]
    assert round(float(expected[n]), 2) == power_bi, name          # the card / table value (2 decimals)
    assert sql == pytest.approx(float(expected[n]), abs=5e-7), name  # the SQL value as written (6 decimals)


def test_doc_lists_every_measure_with_its_dax(doc_rows):
    text = DOC.read_text(encoding="utf-8")
    for name, _, _ in doc_rows.values():
        assert f"{name} =" in text, f"no DAX for {name}"


@pytest.fixture(scope="module")
def page_rows():
    rows = {int(m[1]): (m[2], float(m[4])) for m in PAGE_ROW.finditer(DOC.read_text(encoding="utf-8"))}
    assert sorted(rows) == list(range(1, 15))
    return rows


@pytest.fixture(scope="module")
def page_expected():
    t = load_tables(ROOT / "outputs", ["mart_lane_state_base_year", "mart_demand_monthly_region", "model_run",
                                       "model_scenario_summary", "model_sensitivity_point", "model_forecast_metric"])
    runs = t["model_run"]
    run_of = lambda cmd: runs.loc[runs["command"] == cmd, "run_id"].astype(int).tolist()
    (scen_run,), (var_run,), (fc_run,) = run_of("scenarios"), run_of("no-speedup"), run_of("forecast")
    lanes = t["mart_lane_state_base_year"]
    s = t["model_scenario_summary"]
    pick = lambda sid: s[(s["run_id"] == scen_run) & (s["scenario_id"] == sid) & (s["volume_level"] == "scaled")]
    s04, s06 = pick("S04_parcel_rate_up_20"), pick("S06_busiest_hub_down")
    assert len(s04) == 1 and len(s06) == 1
    points = t["model_sensitivity_point"]
    sens_runs = run_of("sensitivity")

    def point(sweep, value):
        p = points[points["run_id"].isin(sens_runs) & (points["sweep_id"] == sweep) & (points["value"] == value)]
        assert len(p) == 1 and p["status"].iloc[0] in SOLVED
        return p.iloc[0]
    sw9_runs = [r for r in run_of("sensitivity") if ((points["run_id"] == r) & (points["sweep_id"] == "SW9")).any()]
    assert len(sw9_runs) == 1

    def ceiling(run):
        ok, _ = frontier_points(points, run, 10)
        assert ok["ceiling"].sum() == 1
        return float(ok.loc[ok["ceiling"], "value"].iloc[0])

    demand = t["mart_demand_monthly_region"]
    m = t["model_forecast_metric"]
    ses = m[(m["run_id"] == fc_run) & (m["series"] == "ALL") & (m["method"] == "ses") & (m["h"] == 1)]
    assert len(ses) == 1
    return {1: lanes["shipments"].sum(), 2: lanes["freight_paid"].sum() / 1e6,
            3: lanes["freight_paid"].sum() / lanes["shipments"].sum(),
            4: s04["total_cost"].iloc[0] / 1e6, 5: s06["delta_cost"].iloc[0] / 1e6,
            6: ceiling(sw9_runs[0]), 7: ceiling(var_run),
            8: demand.loc[demand["month_start"].astype(str).str.startswith("2017-11"), "shipments"].sum(),
            9: ses["mase"].iloc[0], 10: ses["mape_pct"].iloc[0],
            11: s04["last_leg_cost"].iloc[0] / 1e6, 12: s04["total_cost"].iloc[0] / 1e6,
            13: point("SW5", 1.2)["total_cost"] / 1e6,
            14: point("SW2", 2.25)["n_hubs_s"] + point("SW2", 2.25)["n_hubs_l"]}


@pytest.mark.parametrize("n", range(1, 15))
def test_documented_page_values_match_the_export(page_rows, page_expected, n):
    name, power_bi = page_rows[n]
    assert round(float(page_expected[n]), 2) == power_bi, name


def test_doc_lists_every_page_measure_with_its_dax(page_rows):
    text = DOC.read_text(encoding="utf-8")
    for name, _ in page_rows.values():
        assert f"{name} =" in text, f"no DAX for {name}"


def test_cost_parts_add_up_to_the_total_for_every_solved_case():
    """The Network design waterfall shows the five parts and a total: they must agree for every case it can show."""
    t = load_tables(ROOT / "outputs", ["model_scenario_summary", "model_run"])
    runs = t["model_run"]
    s = t["model_scenario_summary"]
    s = s[s["run_id"].isin(runs.loc[runs["command"] == "scenarios", "run_id"]) & s["status"].isin(SOLVED)]
    assert len(s) == 19
    parts = s[["direct_cost", "last_leg_cost", "first_mile_handling_cost", "linehaul_cost", "fixed_cost"]].sum(axis=1)
    assert (parts - s["total_cost"]).abs().max() < 1e-3      # R$, on totals of R$ 10^6-10^8


def input_labels() -> dict[str, str]:
    """parameter -> plain name, from the documented Input calculated column."""
    text = DOC.read_text(encoding="utf-8")
    block = re.search(r"```dax-calc\nInput =\n(.*?)```", text, re.S)
    assert block, "no Input block in measures.md"
    return dict(re.findall(r'^\s+"([^"]+)", "([^"]+)",$', block[1], re.M))


def test_where_the_recommendation_holds_matches_the_export():
    """Recompute, per sweep SW1-SW8, what the Stable range measure shows: the lowest and highest tested value at which
    the solved model opens exactly the S01 hubs, how many points do, how many were tested, and that they form one
    unbroken range."""
    t = load_tables(ROOT / "outputs", ["model_scenario_summary", "model_sensitivity_point", "model_run"])
    runs = t["model_run"]
    run_of = lambda cmd: runs.loc[runs["command"] == cmd, "run_id"].astype(int).tolist()
    s = t["model_scenario_summary"]
    s01 = s[s["run_id"].isin(run_of("scenarios")) & (s["scenario_id"] == "S01_base") & (s["volume_level"] == "scaled")]
    assert len(s01) == 1
    base = s01["hub_vector"].iloc[0]
    p = t["model_sensitivity_point"]
    p = p[p["run_id"].isin(run_of("sensitivity"))]
    labels = input_labels()
    rows = {m[1]: (m[2], float(m[3]), float(m[4]), int(m[5]), int(m[6]))
            for m in HOLDS_ROW.finditer(DOC.read_text(encoding="utf-8"))}
    assert sorted(rows) == [f"SW{i}" for i in range(1, 9)]
    for sweep, (label, lo, hi, n_in, n_pts) in rows.items():
        g = p[p["sweep_id"] == sweep]
        params = g["parameter"].unique()
        assert len(params) == 1 and labels.get(params[0]) == label, (sweep, params, label)
        same = g[g["status"].isin(SOLVED) & (g["hub_vector"] == base)]
        span = g[(g["value"] >= same["value"].min()) & (g["value"] <= same["value"].max())]
        assert len(same) == len(span), f"{sweep}: the documented range is not unbroken"
        assert (same["value"].min(), same["value"].max(), len(same), len(g)) == (lo, hi, n_in, n_pts), sweep


def test_every_explorer_sweep_parameter_has_a_plain_name():
    t = load_tables(ROOT / "outputs", ["model_sensitivity_point"])
    p = t["model_sensitivity_point"]
    used = set(p.loc[p["sweep_id"].isin([f"SW{i}" for i in range(1, 9)]), "parameter"])
    assert used <= set(input_labels()), sorted(used - set(input_labels()))
