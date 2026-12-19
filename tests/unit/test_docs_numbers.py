"""Numbers quoted in the documentation (Phase 13, spec Sec. 21 step 21: "each number traced"). Every value in the
tables checked here is recomputed from the committed export in outputs/tables, so a document cannot drift from the
published results. No database needed."""
import re

import pytest

from hubnet.config import project_root
from hubnet.figures import load_tables

ROOT = project_root()


def table_rows(path, heading):
    """First-column label -> second-column value of the first pipe table under a heading line of a markdown file."""
    text = (ROOT / path).read_text(encoding="utf-8")
    start = text.index(heading)
    rows = {}
    for line in text[start:].splitlines()[1:]:
        if line.startswith("#"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 2 and not set(cells[0]) <= set("-: "):
            rows[cells[0]] = cells[1]
        elif rows and not line.startswith("|"):
            break
    return rows


@pytest.fixture(scope="module")
def observed():
    t = load_tables(ROOT / "outputs", ["mart_lane_state_base_year", "mart_origin_concentration"])
    lanes, origin = t["mart_lane_state_base_year"], t["mart_origin_concentration"]
    ships, freight = lanes["shipments"].sum(), lanes["freight_paid"].sum()
    region = lanes.groupby("dest_region")[["freight_paid", "shipments"]].sum()
    per_ship = region["freight_paid"] / region["shipments"]
    top = lanes.sort_values("freight_paid", ascending=False).head(10)
    sp = origin[(origin["level"] == "state") & (origin["origin_key"] == "SP")]
    assert len(sp) == 1
    return {
        "Delivered shipments": f"{ships:,}",
        "Freight paid by customers": f"R$ {freight / 1e6:.2f} M (R$ {freight / ships:.2f} per shipment)",
        "Share of shipped weight sent by sellers in São Paulo state": f"{sp['kg_share_pct'].iloc[0]:.1f}%",
        "Freight paid per shipment, North vs Southeast customers": f"R$ {per_ship['N']:.2f} vs R$ {per_ship['SE']:.2f}",
        f"Share of freight spend on the 10 most expensive of {len(lanes)} lanes":
            f"{top['freight_paid'].sum() / freight * 100:.1f}% ({(top['origin_state'] == 'SP').sum()} of the 10 start "
            "in São Paulo)",
    }


def test_business_problem_observed_facts(observed):
    rows = table_rows("docs/business_problem.md", "## Why it matters in this data")
    assert rows.pop("Fact") == "Value"
    assert rows == observed


def test_business_problem_states_the_base_year_tonnage():
    t = load_tables(ROOT / "outputs", ["mart_lane_state_base_year"])
    tonnes = t["mart_lane_state_base_year"]["kg"].sum() / 1000
    text = (ROOT / "docs/business_problem.md").read_text(encoding="utf-8")
    assert re.search(rf"about {round(tonnes)} tonnes", text), round(tonnes)
