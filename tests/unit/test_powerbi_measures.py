"""powerbi/measures.md against the committed export (Phase 12). The 8 reconciled measures' Power BI and SQL values
written in the doc must equal what outputs/tables gives, so the doc can't drift from the published results.
No database needed."""
import re

import pytest

from hubnet.config import project_root
from hubnet.figures import load_tables

ROOT = project_root()
DOC = ROOT / "powerbi" / "measures.md"
ROW = re.compile(r"^\| (\d) \| ([^|]+?) \| (Scenario|Modeled) \| ([\d.]+) \| ([\d.]+) \|", re.M)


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
