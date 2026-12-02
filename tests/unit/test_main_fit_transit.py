"""The fit-transit command line: parser wiring and the printed summary (no database)."""
from hubnet.__main__ import build_parser, transit_summary
from hubnet.transit_run import TransitRunResult


def _result(gates, failing=False):
    fit = {"fit_first_month": "2018-06-01", "fit_last_month": "2018-08-01", "n_parcels": 18161,
           "r2_log": 0.543, "design_shift": -0.1152, "n_resid": 6194}
    coef = [{"term": "ln_km", "estimate": 0.258}, {"term": "same_state", "estimate": -0.309}]
    ev = [{"model": "T0", "group_key": "all", "mae_days": 3.24},
          {"model": "TM1", "group_key": "all", "mae_days": 2.85}]
    cal = [{"group_key": "all", "group_value": "all", "d_days": d, "diff_pp": x, "gated": True, "passes": True}
           for d, x in ((5, 4.8), (7, 2.9), (10, -1.6), (14, -2.6), (21, -2.3))]
    cal += [{"group_key": "dest_region", "group_value": "CO", "d_days": 14,
             "diff_pp": -10.2 if failing else -6.0, "gated": True, "passes": not failing},
            {"group_key": "dest_region", "group_value": "N", "d_days": 14, "diff_pp": -15.0,
             "gated": False, "passes": True}]
    return TransitRunResult(fit=fit, coef=coef, eval=ev, calibration=cal, resid=[], range=[],
                            gates=gates, note="")


def test_fit_transit_is_a_command():
    assert build_parser().parse_args(["fit-transit"]).command == "fit-transit"


def test_summary_shows_gates_fit_and_effects():
    lines = transit_summary(_result({"a": True, "b": True, "c": True}))
    assert "PASS  2.85 d vs 3.24 d" in lines[0]
    assert "PASS  worst +4.8 at D=5" in lines[1]
    assert lines[2].endswith("1 gated regions")                      # N is not gated
    assert "18,161 parcels" in lines[3] and "design shift -0.1152 (x0.891 days)" in lines[3]
    assert "6,194 residuals" in lines[3]
    assert "distance elasticity 0.258; same state x0.734 days" in lines[4]


def test_summary_names_the_failing_region():
    lines = transit_summary(_result({"a": True, "b": True, "c": False}, failing=True))
    assert "FAIL" in lines[2] and "failing: CO D=14 (-10.2)" in lines[2]
