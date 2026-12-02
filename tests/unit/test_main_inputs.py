"""hubnet inputs: the parser knows the command; the summary prints gates, sources, costs and M0."""
from pathlib import Path
from types import SimpleNamespace

from hubnet.__main__ import build_parser, inputs_summary
from hubnet.network_inputs import derived_costs, typed_values
from hubnet.params import load_parameters

ROOT = Path(__file__).resolve().parents[2]


def _ni(checks):
    costs = derived_costs(typed_values(load_parameters(ROOT)), 20.36, 1.25)
    summary = {"commodities": 5675.0, "design_shipments": 74464.9, "design_billable_kg": 243032.48,
               "candidate_hubs": 18.0, "lanes": 378.0, "routes_kept": 9683.0, "routes_excluded_range": 0.0,
               "share_shipments_with_hub_option": 0.766, "m0_cost": 1878170.79, "observed_base_freight": 1656729.31,
               "m0_vs_observed": 1.1337, "fallback_commodities": 1.0, "handoff_imputed_commodities": 7.0,
               "unseen_region_direct_parcels": 17.0, "routes_unseen_region": 103.0,
               **{f"m0_service_{d}": p for d, p in ((5, .245), (7, .448), (10, .69), (14, .856), (21, .954))}}
    return SimpleNamespace(summary=summary, costs=costs, checks=checks,
                           settings={"volume": 1.0, "growth_case": "central", "d_values": (5, 7, 10, 14, 21)})


def test_parser_has_inputs_command():
    assert build_parser().parse_args(["inputs"]).command == "inputs"


def test_inputs_summary_lines():
    lines = inputs_summary(_ni({"a": True, "b": True}), {"fit-freight": 116, "fit-transit": 117, "forecast": 191})
    assert lines[0] == "Checks: 2 of 2 pass"
    assert "freight run 116, transit run 117, forecast run 191; volume x1, growth central" in lines[1]
    assert "design-year shipments 74,465, billable 243.0 t" in lines[2]
    assert "18 candidate hubs, 378 lanes, 9,683 routes (excluded by range 0)" in lines[3]
    assert "hub S R$ 1.61M/yr" in lines[4]
    assert "M0 (all direct, modeled) R$ 1,878,171/yr vs observed base-year freight R$ 1,656,729 (x1.134)" == lines[5]
    assert lines[6].endswith("21 d 95.4%")
    assert "routes from unseen-region hubs 103" in lines[7]


def test_inputs_summary_names_failing_checks():
    lines = inputs_summary(_ni({"a": True, "recon_base_shipments": False}), {"fit-freight": 1, "fit-transit": 2, "forecast": 3})
    assert lines[0] == "Checks: 1 of 2 pass; failing: recon_base_shipments"
