"""The fit-freight command line: parser wiring and the printed summary (no database)."""
from hubnet.__main__ import build_parser, freight_summary
from hubnet.freight_run import FreightRunResult


def _result(gates, failing_band=False):
    fit = {"fit_first_month": "2018-06-01", "fit_last_month": "2018-08-01", "n_parcels": 18921,
           "r2_log": 0.744, "design_level_factor": 1.0785, "distance_knots_km": [100, 300, 1000]}
    coef = [{"term": t, "estimate": v} for t, v in
            [("ln_kg", 0.233), ("ln_items", 0.702), ("ln_km", 0.041), ("ln_km_over_100", 0.210),
             ("ln_km_over_300", -0.154), ("ln_km_over_1000", 0.382)]]
    ev = [{"model": "B0", "group_key": "all", "group_value": "all", "mae": 18.70,
           "total_error_pct": -2.5, "gated": False, "passes": True},
          {"model": "FM1", "group_key": "all", "group_value": "all", "mae": 6.86,
           "total_error_pct": -1.8, "gated": True, "passes": True},
          {"model": "FM1", "group_key": "km_band", "group_value": "2000+", "mae": 9.0,
           "total_error_pct": -14.0 if failing_band else -4.0, "gated": True, "passes": not failing_band}]
    return FreightRunResult(fit=fit, coef=coef, eval=ev, range=[], gates=gates, note="")


def test_fit_freight_is_a_command():
    assert build_parser().parse_args(["fit-freight"]).command == "fit-freight"


def test_summary_shows_gates_fit_and_cumulative_distance_elasticities():
    lines = freight_summary(_result({"a": True, "b": True, "c": True}))
    assert "PASS  R$ 6.86 vs R$ 18.70" in lines[0]
    assert "PASS  -1.8%" in lines[1]
    assert lines[2].endswith("1 gated groups")
    assert "18,921 parcels" in lines[3] and "design level 1.0785" in lines[3]
    assert "0-100 km 0.041, 100-300 km 0.251, 300-1000 km 0.097, 1000+ km 0.479" in lines[4]


def test_summary_names_the_failing_group():
    lines = freight_summary(_result({"a": True, "b": True, "c": False}, failing_band=True))
    assert "FAIL" in lines[2] and "failing: km_band=2000+ (-14.0%)" in lines[2]
