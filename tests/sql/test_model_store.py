"""hubnet.model_store against the real database. Every test rolls back: nothing is kept."""
import datetime as dt

import numpy as np
import psycopg
import pytest

from hubnet import __version__, db, model_store as ms
from hubnet.config import project_root


@pytest.fixture
def conn():
    try:
        c = db.connect()
    except Exception as exc:  # no database configured or reachable
        pytest.skip(f"database not available: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def _fit_row(**kw):
    row = {"fit_first_month": dt.date(2018, 6, 1), "fit_last_month": dt.date(2018, 8, 1),
           "window_months": np.int64(3), "n_parcels": np.int64(19000), "n_below_min_freight": 7,
           "weight_col": "actual_kg", "min_freight": 1.0, "distance_floor_km": 5.0,
           "distance_knots_km": [100, 300, 1000], "base_month": dt.date(2018, 6, 1),
           "r2_log": np.float64(0.66), "design_level_factor": np.float64(1.234567),
           "level_first_month": dt.date(2018, 6, 1), "level_last_month": dt.date(2018, 8, 1),
           "holdout_first_month": dt.date(2018, 5, 1), "holdout_last_month": dt.date(2018, 8, 1),
           "gate_a_pass": np.bool_(True), "gate_b_pass": True, "gate_c_pass": False}
    row.update(kw)
    return row


def test_start_run_records_command_version_and_commit(conn):
    run_id = ms.start_run(conn, "fit-freight", project_root())
    cmd, ver, commit, status = conn.execute(
        "SELECT command, hubnet_version, git_commit, status FROM model.run WHERE run_id = %s",
        (run_id,)).fetchone()
    assert (cmd, ver, status) == ("fit-freight", __version__, None)
    assert commit                                    # short hash, maybe with -dirty


def test_unknown_command_is_refused_by_the_database(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        ms.start_run(conn, "fit-anything", project_root())


def test_write_rows_accepts_numpy_values_dates_lists_and_nan(conn):
    run_id = ms.start_run(conn, "fit-freight", project_root())
    assert ms.write_rows(conn, "freight_fit", run_id, [_fit_row()]) == 1
    knots, level, gate_a = conn.execute(
        "SELECT distance_knots_km, design_level_factor, gate_a_pass FROM model.freight_fit WHERE run_id = %s",
        (run_id,)).fetchone()
    assert knots == [100, 300, 1000] and float(level) == pytest.approx(1.234567) and gate_a is True
    coef = [{"term": "ln_kg", "estimate": np.float64(0.19), "std_error": 0.01,
             "t_value": 19.0, "p_value": 0.0},
            {"term": "Intercept", "estimate": 1.0, "std_error": 0.1, "t_value": 10.0, "p_value": 0.0}]
    assert ms.write_rows(conn, "freight_fit_coef", run_id, coef) == 2
    ev = [{"model": "FM1", "group_key": "all", "group_value": "all", "n_parcels": np.int64(25000),
           "share_of_spend_pct": 100.0, "mae": float("nan"), "total_error_pct": -1.8,
           "gated": True, "passes": np.bool_(True)}]
    ms.write_rows(conn, "freight_fit_eval", run_id, ev)
    assert conn.execute("SELECT mae FROM model.freight_fit_eval WHERE run_id = %s",
                        (run_id,)).fetchone()[0] is None     # NaN stored as NULL


def test_finish_run_sets_status_and_latest_pass_ignores_fail(conn):
    root = project_root()
    first, second, third = (ms.start_run(conn, "fit-freight", root) for _ in range(3))
    ms.finish_run(conn, first, "PASS")
    ms.finish_run(conn, second, "PASS")
    ms.finish_run(conn, third, "FAIL", note="gate (c) failed")
    status, note, finished = conn.execute(
        "SELECT status, note, finished_at FROM model.run WHERE run_id = %s", (third,)).fetchone()
    assert (status, note) == ("FAIL", "gate (c) failed") and finished is not None
    assert ms.latest_pass_run(conn, "fit-freight") == second    # newest PASS, not the FAIL


def test_bad_requests_are_refused_before_touching_the_database(conn):
    run_id = ms.start_run(conn, "fit-freight", project_root())
    with pytest.raises(ms.ModelStoreError, match="unknown result table"):
        ms.write_rows(conn, "run", run_id, [{"note": "x"}])
    with pytest.raises(ms.ModelStoreError, match="no rows"):
        ms.write_rows(conn, "freight_fit_coef", run_id, [])
    with pytest.raises(ms.ModelStoreError, match="same columns"):
        ms.write_rows(conn, "freight_fit_coef", run_id, [{"term": "a"}, {"estimate": 1.0}])
    with pytest.raises(ms.ModelStoreError, match="status"):
        ms.finish_run(conn, run_id, "OK")
    with pytest.raises(ms.ModelStoreError, match="no run_id"):
        ms.finish_run(conn, -1, "PASS")


def test_save_freight_run_stores_every_table_and_marks_a_failed_gate(conn):
    from hubnet.freight_run import FreightRunResult
    result = FreightRunResult(
        fit=_fit_row(),
        coef=[{"term": "ln_kg", "estimate": 0.2, "std_error": 0.01, "t_value": 20.0, "p_value": 0.0}],
        eval=[{"model": "FM1", "group_key": "km_band", "group_value": "2000+", "n_parcels": 50,
               "share_of_spend_pct": 9.5, "mae": 12.0, "total_error_pct": -14.0, "gated": True,
               "passes": False}],
        range=[{"same_state": True, "n_parcels": 10, "min_km": 5.0, "max_km": 900.0},
               {"same_state": False, "n_parcels": 20, "min_km": 5.0, "max_km": 3400.0}],
        gates={"a": True, "b": True, "c": False}, note="failed gate(s): (c)")
    run_id = ms.save_freight_run(conn, result, project_root())
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.freight_fit WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.freight_fit_coef WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.freight_fit_eval WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.freight_fit_range WHERE run_id = %(r)s)""",
        {"r": run_id}).fetchone()
    assert counts == (1, 1, 1, 2)
    assert conn.execute("SELECT status, note FROM model.run WHERE run_id = %s",
                        (run_id,)).fetchone() == ("FAIL", "failed gate(s): (c)")


def test_save_transit_run_stores_all_six_tables_and_the_residual_ranks(conn):
    from hubnet.transit_run import TransitRunResult
    fit = {"fit_first_month": dt.date(2018, 6, 1), "fit_last_month": dt.date(2018, 8, 1),
           "window_months": 3, "n_parcels": 18000, "distance_floor_km": 5.0, "min_transit_days": 0.25,
           "base_month": dt.date(2018, 6, 1), "r2_log": 0.54, "trend_phi": 0.5,
           "design_shift": np.float64(-0.115), "resid_month": dt.date(2018, 8, 1), "n_resid": 3,
           "holdout_first_month": dt.date(2018, 5, 1), "holdout_last_month": dt.date(2018, 8, 1),
           "gate_a_pass": True, "gate_b_pass": True, "gate_c_pass": True}
    result = TransitRunResult(
        fit=fit,
        coef=[{"term": "ln_km", "estimate": 0.26, "std_error": 0.004, "t_value": 65.0, "p_value": 0.0}],
        eval=[{"model": "TM1", "group_key": "all", "group_value": "all", "n_parcels": 100, "mae_days": 2.85}],
        calibration=[{"group_key": "all", "group_value": "all", "d_days": 7, "n_parcels": 100,
                      "share_pct": 100.0, "predicted_pct": 60.0, "observed_pct": 57.1, "diff_pp": 2.9,
                      "gated": True, "passes": True}],
        resid=[{"rank": 1, "resid": -0.9}, {"rank": 2, "resid": 0.0}, {"rank": 3, "resid": 1.1}],
        range=[{"same_state": False, "n_parcels": 60, "min_km": 5.0, "max_km": 3398.6}],
        gates={"a": True, "b": True, "c": True}, note="all gates pass")
    run_id = ms.save_transit_run(conn, result, project_root())
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.transit_fit WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.transit_fit_coef WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.transit_fit_eval WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.transit_calibration WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.transit_resid WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.transit_fit_range WHERE run_id = %(r)s)""",
        {"r": run_id}).fetchone()
    assert counts == (1, 1, 1, 1, 3, 1)
    resid = conn.execute("SELECT resid FROM model.transit_resid WHERE run_id = %s ORDER BY rank",
                         (run_id,)).fetchall()
    assert [r[0] for r in resid] == [-0.9, 0.0, 1.1]
    assert conn.execute("SELECT command, status FROM model.run WHERE run_id = %s",
                        (run_id,)).fetchone() == ("fit-transit", "PASS")


def test_save_forecast_run_stores_all_four_tables(conn):
    from hubnet.forecast_run import ForecastRunResult
    jul, aug = dt.date(2018, 7, 1), dt.date(2018, 8, 1)
    summary = {"series": "ALL", "method": "ses", "mean_mase": 0.59, "band_mape_pct": 9.6, "alpha": 0.75,
               "beta": None, "origin_month": jul, "first_month": aug, "last_month": dt.date(2019, 7, 1),
               "annual_low": 69000.0, "annual_central": 76000.0, "annual_high": 83000.0,
               "base_year_shipments": 74000.0, "g_low": 0.93, "g_central": 1.03, "g_high": 1.12,
               "base_year_kg": 170000.0, "kg_per_shipment": 2.3, "design_kg_low": 1.0,
               "design_kg_central": 2.0, "design_kg_high": 3.0}
    result = ForecastRunResult(
        eval=[{"series": "ALL", "method": "ses", "origin_month": dt.date(2018, 6, 1), "target_month": jul,
               "h": 1, "train_last_month": dt.date(2018, 6, 1), "actual": 6334.0, "forecast": 6300.0,
               "error": -34.0, "scale": 900.0, "alpha": np.float64(0.75), "beta": np.nan}],
        metric=[{"series": "ALL", "method": "ses", "h": 1, "n_pairs": 7, "mae": 400.0, "rmse": 450.0,
                 "mape_pct": 6.6, "bias": -78.0, "mase": 0.51, "selected": True}],
        design=[{"series": "ALL", "method": "ses", "month": aug, "h": 1, "forecast": 6360.0, "selected": True}],
        summary=[summary],
        checks={"series": True, "window": True, "pairs": True, "leakage": True, "band": True},
        note="all checks pass; regions sum -0.9% vs national central")
    run_id = ms.save_forecast_run(conn, result, project_root())
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.forecast_eval WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.forecast_metric WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.forecast_design_year WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.forecast_summary WHERE run_id = %(r)s)""",
        {"r": run_id}).fetchone()
    assert counts == (1, 1, 1, 1)
    assert conn.execute("SELECT beta FROM model.forecast_eval WHERE run_id = %s", (run_id,)).fetchone() == (None,)
    assert conn.execute("SELECT command, status FROM model.run WHERE run_id = %s",
                        (run_id,)).fetchone() == ("forecast", "PASS")
