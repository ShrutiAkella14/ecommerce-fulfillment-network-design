"""The Phase 12 bi model views (sql/70_model/71_bi_model_views.sql) against the committed export (Phase 12,
step 20b). Read-only on olist_network. The views and outputs/tables both come from the frozen runs, so every
row count, status and total here must agree. Before `hubnet build-sql` creates the views, or before
`hubnet freeze` fills model.final_run, there is nothing to compare and each test passes without a check."""
from __future__ import annotations

import numpy as np
import pandas as pd
import psycopg
import pytest

from hubnet import bi, db
from hubnet.config import project_root
from hubnet.export import load_final_runs
from hubnet.figures import frontier_points, load_tables

ROOT = project_root()
KEY = ["run_id", "scenario_id", "volume_level"]


@pytest.fixture(scope="module")
def views():
    try:
        conn = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with conn:
        built = conn.execute("SELECT count(*) FROM information_schema.views WHERE table_schema = 'bi' "
                             "AND table_name = ANY(%s)", (list(bi.MODEL_VIEWS),)).fetchone()[0] == len(bi.MODEL_VIEWS)
        frozen = built and conn.execute("SELECT count(*) FROM model.final_run").fetchone()[0] > 0
    if not frozen:
        return None                               # before build-sql (re)creates every view, or before hubnet freeze
    return {name: bi.read_view(name) for name in bi.MODEL_VIEWS}


@pytest.fixture(scope="module")
def export():
    return load_tables(ROOT / "outputs", ["model_scenario_summary", "model_scenario_hub", "model_scenario_linehaul",
                                          "model_scenario_flow", "model_scenario_kpi", "model_network_commodity",
                                          "model_sensitivity_point", "model_switch_point", "model_run",
                                          "model_forecast_eval", "model_forecast_metric", "model_forecast_design_year",
                                          "model_forecast_summary", "model_freight_fit_eval", "model_transit_fit_eval",
                                          "model_transit_calibration", "model_solution_check", "model_param_snapshot",
                                          "mart_demand_monthly_region"])


def _key(df: pd.DataFrame) -> pd.Series:
    return df["run_id"].astype(str) + "|" + df["scenario_id"] + "|" + df["volume_level"]


def _close(a, b) -> bool:
    return np.allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), rtol=1e-9, atol=1e-6, equal_nan=True)


def test_final_run_view_is_the_config(views):
    if views is None:
        return
    got = views["v_final_run"].sort_values("run_id")
    want = load_final_runs(ROOT)
    assert got["run_id"].tolist() == [r.run_id for r in want]
    assert got["command"].tolist() == [r.command for r in want]
    assert set(got["status"]) == {"PASS"}


def test_scenario_view_equals_the_export(views, export):
    if views is None:
        return
    v = views["v_scenario"].set_index("case_key").sort_index()
    s = export["model_scenario_summary"].assign(case_key=lambda d: _key(d)).set_index("case_key").sort_index()
    assert v.index.tolist() == s.index.tolist()                         # 26 cases of runs 615 and 858
    assert (v["status"] == s["status"]).all()
    assert (v["is_solved"] == s["status"].isin(["Optimal", "Feasible"])).all()
    for col in ("total_cost", "direct_cost", "last_leg_cost", "first_mile_handling_cost", "linehaul_cost",
                "fixed_cost", "shipments", "hub_share_shipments", "service_10", "delta_cost"):
        assert _close(v[col], s[col]), col
    assert v.loc[~v["is_solved"], ["total_cost", "n_hubs", "k29_mean_lead_days"]].isna().all().all()
    assert set(v.loc[v["run_id"] == v["run_id"].min(), "transit_case"]) == {"calibrated"}
    assert set(v.loc[v["run_id"] == v["run_id"].max(), "transit_case"]) == {"no further speed-up"}


def test_k29_k30_come_from_the_frozen_kpi_run(views, export):
    if views is None:
        return
    v = views["v_scenario"].set_index("case_key")
    k = export["model_scenario_kpi"].rename(columns={"run_id": "kpi_run", "source_run_id": "run_id"})
    k = k.assign(case_key=lambda d: _key(d)).set_index("case_key")
    solved = v.index[v["is_solved"]]
    assert sorted(solved) == sorted(k.index)                            # one K29 / K30 per solved case
    assert _close(v.loc[k.index, "k29_mean_lead_days"], k["mean_lead_days"])
    assert _close(v.loc[k.index, "k30_tonne_km"], k["tonne_km"])


def test_hub_and_linehaul_views_equal_the_export(views, export):
    if views is None:
        return
    for name, table, total in (("v_scenario_hub", "model_scenario_hub", "throughput_parcels"),
                               ("v_scenario_linehaul", "model_scenario_linehaul", "lane_cost")):
        v, e = views[name], export[table]
        assert len(v) == len(e), name
        got = v.groupby("case_key")[total].sum().sort_index()
        want = e.assign(case_key=_key(e)).groupby("case_key")[total].sum().sort_index()
        assert got.index.tolist() == want.index.tolist() and _close(got, want), name
    lh = views["v_scenario_linehaul"]
    assert lh[["origin_lat", "origin_lng", "hub_lat", "hub_lng"]].notna().all().all()   # every lane can be mapped


def test_routing_view_adds_up_to_each_case(views, export):
    if views is None:
        return
    r = views["v_scenario_routing"]
    flows = export["model_scenario_flow"]
    assert r["commodities"].sum() == len(flows)                          # every flow row lands in one group
    s = views["v_scenario"].set_index("case_key")
    by_case = r.groupby("case_key")[["shipments", "parcel_cost"]].sum()
    assert _close(by_case["shipments"], s.loc[by_case.index, "shipments"])
    want_cost = flows.assign(case_key=_key(flows)).groupby("case_key")["parcel_cost"].sum()
    assert _close(by_case["parcel_cost"], want_cost.loc[by_case.index])
    hub_share = r[r["route_type"] == "hub"].groupby("case_key")["shipments"].sum() / by_case["shipments"]
    assert _close(hub_share.reindex(by_case.index).fillna(0.0), s.loc[by_case.index, "hub_share_shipments"])


def test_sensitivity_view_equals_the_export(views, export):
    if views is None:
        return
    v = views["v_sensitivity"].set_index("point_key").sort_index()
    p = export["model_sensitivity_point"]
    p = p.assign(point_key=p["run_id"].astype(str) + "|" + p["sweep_id"] + "|" + p["point_no"].astype(str))
    p = p.set_index("point_key").sort_index()
    assert v.index.tolist() == p.index.tolist()                         # 158 points of runs 614, 616 and 858
    assert (v["status"] == p["status"]).all()
    for col in ("value", "total_cost", "linehaul_cost", "hub_share_shipments", "service_10"):
        assert _close(v[col], p[col]), col
    assert v.loc[~v["is_solved"], ["total_cost", "n_hubs", "extra_cost_vs_s01"]].isna().all().all()
    s = export["model_scenario_summary"]
    runs = export["model_run"]
    scenarios_run = runs.loc[runs["command"] == "scenarios", "run_id"]
    s01 = s[(s["scenario_id"] == "S01_base") & s["run_id"].isin(scenarios_run)].set_index("volume")["total_cost"]
    want = p["total_cost"] - p["volume"].map(s01)                       # same volume only; NaN elsewhere
    assert _close(v["extra_cost_vs_s01"], want)


def test_ceiling_flag_matches_the_figure_rule(views, export):
    """is_ceiling is the Phase 10 rule the figures use (frontier_points): solved, within 1 point of the first
    infeasible target of the same run and D."""
    if views is None:
        return
    v = views["v_sensitivity"]
    pts = export["model_sensitivity_point"]
    for run in sorted(pts.loc[pts["sweep_id"] == "SW9", "run_id"].unique()):
        for d in (5, 7, 10, 14, 21):
            ok, first_bad = frontier_points(pts, int(run), d)
            got = v[(v["run_id"] == run) & (v["sweep_id"] == "SW9") & (v["d_days"] == d) & v["is_solved"]]
            assert sorted(got.loc[got["is_ceiling"], "point_no"]) == sorted(ok.loc[ok["ceiling"], "point_no"])
            assert _close(got["first_infeasible_value"].unique(), [first_bad])


def test_switch_point_view_equals_the_export(views, export):
    if views is None:
        return
    v = views["v_switch_point"].sort_values(["run_id", "sweep_id", "seq"]).reset_index(drop=True)
    e = export["model_switch_point"].sort_values(["run_id", "sweep_id", "seq"]).reset_index(drop=True)
    assert len(v) == len(e)
    assert _close(v["from_value"], e["from_value"]) and _close(v["to_value"], e["to_value"])
    count = lambda col: col.fillna("").map(lambda h: len([x for x in h.split(",") if x]))
    assert v["from_n_hubs"].tolist() == count(e["from_hubs"]).tolist()
    assert v["to_n_hubs"].tolist() == count(e["to_hubs"]).tolist()


def test_forecast_line_has_the_three_lines(views, export):
    if views is None:
        return
    v = views["v_forecast_line"]
    summary = export["model_forecast_summary"].set_index("series")
    mart = export["mart_demand_monthly_region"]
    lines = v.groupby("line").size().to_dict()
    assert lines == {"actual": len(mart) + mart["month_start"].nunique(),         # regions plus ALL
                     "backtest, 1 month ahead": int(export["model_forecast_eval"].merge(
                         summary.reset_index()[["series", "method"]]).query("h == 1").shape[0]),
                     "design-year forecast": int(export["model_forecast_design_year"]["selected"].sum())}
    assert dict(zip(v["line"], v["value_class"])) == {"actual": "Observed", "backtest, 1 month ahead": "Modeled",
                                                      "design-year forecast": "Forecast"}
    design = v[v["line"] == "design-year forecast"].groupby("series")[["shipments", "shipments_low",
                                                                       "shipments_high"]].sum()
    for col, want in (("shipments", "annual_central"), ("shipments_low", "annual_low"),
                      ("shipments_high", "annual_high")):
        assert _close(design[col], summary.loc[design.index, want]), col   # the monthly band adds up to the annual one
    actual_all = v[(v["line"] == "actual") & (v["series"] == "ALL")]["shipments"].sum()
    assert actual_all == mart["shipments"].sum()


@pytest.mark.parametrize("view, table, column", [
    ("v_forecast_accuracy", "model_forecast_metric", "mase"),
    ("v_forecast_summary", "model_forecast_summary", "g_central"),
    ("v_freight_validation", "model_freight_fit_eval", "total_error_pct"),
    ("v_transit_validation", "model_transit_fit_eval", "mae_days"),
    ("v_transit_calibration", "model_transit_calibration", "diff_pp"),
    ("v_assumption", "model_param_snapshot", "value"),
])
def test_straight_views_equal_the_export(views, export, view, table, column):
    if views is None:
        return
    v, e = views[view], export[table]
    if view == "v_assumption":                                          # the ledger of the frozen inputs run only
        runs = export["model_run"]
        e = e[e["run_id"].isin(runs.loc[runs["command"] == "inputs", "run_id"])]
    assert len(v) == len(e)
    assert _close(np.sort(v[column].astype(float).fillna(-1e18)), np.sort(e[column].astype(float).fillna(-1e18)))


def test_solution_check_summary_counts_every_check(views, export):
    if views is None:
        return
    v = views["v_solution_check_summary"].set_index(["run_id", "case_kind"]).sort_index()
    e = export["model_solution_check"].groupby(["run_id", "case_kind"])["passed"].agg(["size", "sum"]).sort_index()
    assert v.index.tolist() == e.index.tolist()
    assert v["n_checks"].tolist() == e["size"].tolist() and v["n_passed"].tolist() == e["sum"].tolist()
