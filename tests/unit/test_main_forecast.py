"""The forecast command line: parser wiring and the printed summary (no database)."""
from hubnet.__main__ import build_parser, forecast_summary
from hubnet.forecast_run import ForecastRunResult


def _result(checks):
    summary = [{"series": "ALL", "method": "ses", "mean_mase": 0.59, "band_mape_pct": 9.6,
                "annual_low": 69024.0, "annual_central": 76323.0, "annual_high": 83621.0,
                "g_low": 0.930, "g_central": 1.028, "g_high": 1.126, "design_kg_central": 175000.0},
               {"series": "N", "method": "ma3", "mean_mase": 0.85, "band_mape_pct": 16.0,
                "annual_low": 1089.0, "annual_central": 1296.0, "annual_high": 1503.0,
                "g_low": 0.818, "g_central": 0.974, "g_high": 1.129, "design_kg_central": 3300.0}]
    return ForecastRunResult(eval=[], metric=[], design=[], summary=summary, checks=checks, note="")


def test_forecast_is_a_command():
    assert build_parser().parse_args(["forecast"]).command == "forecast"


def test_summary_shows_checks_and_one_line_per_series():
    ok = {"series": True, "window": True, "pairs": True, "leakage": True, "band": True}
    lines = forecast_summary(_result(ok))
    assert lines[0] == "Checks: series PASS, window PASS, pairs PASS, leakage PASS, band PASS"
    assert lines[1].startswith("ALL ses   MASE 0.59  band +-9.6%  annual 69,024 / 76,323 / 83,621")
    assert "g 0.930 / 1.028 / 1.126" in lines[1] and lines[1].endswith("design 175.0 t")
    assert lines[2].startswith("N   ma3   MASE 0.85")


def test_summary_names_a_failed_check():
    bad = {"series": False, "window": True, "pairs": True, "leakage": True, "band": True}
    assert forecast_summary(_result(bad))[0].startswith("Checks: series FAIL, window PASS")
