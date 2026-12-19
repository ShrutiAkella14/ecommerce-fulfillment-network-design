"""Numbers quoted in the documentation (Phase 13, spec Sec. 21 step 21: "each number traced"). Every value in the
tables checked here is recomputed from the committed export in outputs/tables, so a document cannot drift from the
published results. No database needed."""
import re

import numpy as np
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


# ---- fitted-model docs (Phase 13 step 21d): result tables rebuilt from the committed export ----

def T(name):
    return load_tables(ROOT / "outputs", [name])[name]

GRP = {"all": "all", "dest_region": "destination", "origin_region": "origin", "km_band": "distance"}
ORDER = {"all": 0, "dest_region": 1, "origin_region": 2, "km_band": 3}
KM = ["0-100", "100-300", "300-600", "600-1000", "1000-2000", "2000+"]

def freight_eval_table():
    e = T("model_freight_fit_eval")
    e["o1"] = e.group_key.map(ORDER); e["o2"] = e.apply(lambda r: KM.index(r.group_value) if r.group_key == "km_band" else 0, axis=1)
    e = e.sort_values(["o1", "o2", "group_value", "model"])
    lines = ["| Model | Group | Parcels | Share of spend | MAE, R$ per parcel | Total error | Gated |", "|---|---|---|---|---|---|---|"]
    for _, r in e.iterrows():
        g = "all parcels" if r.group_key == "all" else f"{GRP[r.group_key]} {r.group_value}{' km' if r.group_key == 'km_band' else ''}"
        lines.append(f"| {r.model} | {g} | {r.n_parcels:,} | {r.share_of_spend_pct:.1f}% | {r.mae:.2f} | {r.total_error_pct:+.1f}% | {'yes' if r.gated else 'no'} |")
    return "\n".join(lines)

def freight_coef_table():
    c = T("model_freight_fit_coef").set_index("term").estimate
    k = c["ln_km"]; e100 = k + c["ln_km_over_100"]; e300 = e100 + c["ln_km_over_300"]; e1000 = e300 + c["ln_km_over_1000"]
    rows = [("ln(actual kg)", f"{c['ln_kg']:.3f}", "10% heavier → about 2% more freight"),
            ("ln(items)", f"{c['ln_items']:.3f}", f"2 items cost {2 ** c['ln_items']:.2f}× one item"),
            ("Distance elasticity, 0–100 km", f"{k:.3f}", "nearly flat locally"),
            ("Distance elasticity, 100–300 km", f"{e100:.3f}", "rises when leaving the local area"),
            ("Distance elasticity, 300–1000 km", f"{e300:.3f}", "flatter within a region"),
            ("Distance elasticity, over 1000 km", f"{e1000:.3f}", "long haul is expensive"),
            ("Same state", f"{c['same_state']:.3f}", f"× {np.exp(c['same_state']):.2f} (about {100 * (1 - np.exp(c['same_state'])):.0f}% cheaper)"),
            ("June 2018 vs May 2018", f"{c['C(month)[T.2018-06]']:.3f}", f"× {np.exp(c['C(month)[T.2018-06]']):.3f} for the same parcel"),
            ("July 2018 vs May 2018", f"{c['C(month)[T.2018-07]']:.3f}", f"× {np.exp(c['C(month)[T.2018-07]']):.3f} for the same parcel")]
    return "\n".join(["| Term | Estimate | Reading |", "|---|---|---|"] + [f"| {a} | {b} | {d} |" for a, b, d in rows])

def transit_eval_table():
    e = T("model_transit_fit_eval").pivot_table(index=["group_key", "group_value"], columns="model", values=["mae_days", "n_parcels"]).reset_index()
    e["o"] = e.group_key.map(ORDER); e = e.sort_values(["o", "group_value"])
    lines = ["| Group | Parcels | T0 MAE, days | TM1 MAE, days |", "|---|---|---|---|"]
    for _, r in e.iterrows():
        g = "all parcels" if r.group_key.iloc[0] == "all" else f"destination {r.group_value.iloc[0]}"
        lines.append(f"| {g} | {int(r[('n_parcels', 'TM1')]):,} | {r[('mae_days', 'T0')]:.2f} | {r[('mae_days', 'TM1')]:.2f} |")
    return "\n".join(lines)

def transit_cal_table():
    c = T("model_transit_calibration")
    lines = ["| Group | Share of parcels | Within 5 days | 7 days | 10 days | 14 days | 21 days | Gated |", "|---|---|---|---|---|---|---|---|"]
    c["o"] = c.group_key.map(ORDER)
    for (o, gk, gv), g in c.sort_values(["o", "group_value", "d_days"]).groupby(["o", "group_key", "group_value"], sort=True):
        name = "all parcels" if gk == "all" else f"destination {gv}"
        cells = [f"{r.predicted_pct:.1f} vs {r.observed_pct:.1f} ({r.diff_pp:+.1f})" for _, r in g.iterrows()]
        lines.append(f"| {name} | {g.share_pct.iloc[0]:.1f}% | " + " | ".join(cells) + f" | {'yes' if g.gated.iloc[0] else 'no'} |")
    return "\n".join(lines)

def forecast_mase_table():
    m = T("model_forecast_metric"); s = T("model_forecast_summary").set_index("series")
    p = m.groupby(["series", "method"]).mase.mean().unstack()
    lines = ["| Series | Naive | MA(3) | SES | Holt | Selected |", "|---|---|---|---|---|---|"]
    names = {"naive": "Naive", "ma3": "MA(3)", "ses": "SES", "holt": "Holt"}
    for ser in ["ALL", "N", "NE", "CO", "SE", "S"]:
        sel = s.loc[ser, "method"]
        cells = [f"**{p.loc[ser, k]:.2f}**" if k == sel else f"{p.loc[ser, k]:.2f}" for k in ["naive", "ma3", "ses", "holt"]]
        lines.append(f"| {ser} | " + " | ".join(cells) + f" | {names[sel]} |")
    return "\n".join(lines)

def forecast_design_table():
    s = T("model_forecast_summary").set_index("series")
    names = {"ma3": "MA(3)", "ses": "SES"}
    lines = ["| Series | Method | Band | Design-year shipments: low / central / high | Base year | Growth g: low / central / high |", "|---|---|---|---|---|---|"]
    for ser in ["ALL", "N", "NE", "CO", "SE", "S"]:
        r = s.loc[ser]
        meth = names[r.method] + (f" (α {r.alpha:.2f})" if r.method == "ses" else "")
        lines.append(f"| {ser} | {meth} | ±{r.band_mape_pct:.1f}% | {r.annual_low:,.0f} / {r.annual_central:,.0f} / {r.annual_high:,.0f} | {r.base_year_shipments:,.0f} | {r.g_low:.3f} / {r.g_central:.3f} / {r.g_high:.3f} |")
    return "\n".join(lines)


def doc_table(path, header):
    """The pipe table whose header line starts with `header`, as text."""
    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(header))
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return "\n".join(lines[start:end])


@pytest.mark.parametrize("path, header, build", [
    ("docs/freight_model.md", "| Model | Group |", freight_eval_table),
    ("docs/freight_model.md", "| Term | Estimate |", freight_coef_table),
    ("docs/transit_model.md", "| Group | Parcels |", transit_eval_table),
    ("docs/transit_model.md", "| Group | Share of parcels |", transit_cal_table),
    ("docs/forecasting.md", "| Series | Naive |", forecast_mase_table),
    ("docs/forecasting.md", "| Series | Method | Band |", forecast_design_table),
])
def test_model_doc_tables_match_the_export(path, header, build):
    assert doc_table(path, header) == build()


def test_model_doc_headline_numbers():
    freight = T("model_freight_fit_eval").set_index("model").loc[lambda d: d["group_key"] == "all", "mae"]
    fit = T("model_freight_fit").iloc[0]
    text = (ROOT / "docs/freight_model.md").read_text(encoding="utf-8")
    assert f"R$ {freight['FM1']:.2f} per parcel, against R$ {freight['B0']:.2f}" in text
    assert f"**{fit['design_level_factor']:.3f}**" in text
    assert f"({fit['n_parcels']:,} parcels; R² on the log scale {fit['r2_log']:.3f}" in text
    transit = T("model_transit_fit_eval").query("group_key == 'all'").set_index("model")["mae_days"]
    tfit = T("model_transit_fit").iloc[0]
    text = (ROOT / "docs/transit_model.md").read_text(encoding="utf-8")
    assert f"its error is {transit['TM1']:.2f} days, against {transit['T0']:.2f}" in text
    assert f"**φ = {tfit['trend_phi']:.1f}**" in text and f"shift is {tfit['design_shift']:.3f}".replace("-", "\u2212") in text
    assert f"(Jul 2018, {tfit['n_resid']:,} parcels)" in text and f"({tfit['n_parcels']:,} parcels;" in text
    s = T("model_forecast_summary").set_index("series").loc["ALL"]
    text = (ROOT / "docs/forecasting.md").read_text(encoding="utf-8")
    assert f"{s['annual_central']:,.0f} shipments" in text
    assert f"{(s['g_central'] - 1) * 100:.1f}% above the base year, with a band of ±{s['band_mape_pct']:.1f}%" in text
