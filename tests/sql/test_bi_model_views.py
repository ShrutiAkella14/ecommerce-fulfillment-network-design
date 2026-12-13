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
from hubnet.figures import load_tables

ROOT = project_root()
KEY = ["run_id", "scenario_id", "volume_level"]


@pytest.fixture(scope="module")
def views():
    try:
        conn = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with conn:
        built = conn.execute("SELECT to_regclass('bi.v_scenario')").fetchone()[0] is not None
        frozen = built and conn.execute("SELECT count(*) FROM model.final_run").fetchone()[0] > 0
    if not frozen:
        return None                               # before build-sql or before the first hubnet freeze
    return {name: bi.read_view(name) for name in bi.MODEL_VIEWS}


@pytest.fixture(scope="module")
def export():
    return load_tables(ROOT / "outputs", ["model_scenario_summary", "model_scenario_hub", "model_scenario_linehaul",
                                          "model_scenario_flow", "model_scenario_kpi", "model_network_commodity"])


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
