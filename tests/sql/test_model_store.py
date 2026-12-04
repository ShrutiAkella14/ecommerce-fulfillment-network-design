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


def test_save_network_inputs_stores_five_tables_in_order(conn):
    root = project_root()
    fr, tr, fc = (ms.start_run(conn, c, root) for c in ("fit-freight", "fit-transit", "forecast"))
    p = {"p_5": 0.2, "p_7": 0.4, "p_10": 0.6, "p_14": 0.8, "p_21": 0.9}
    rows = {
        "network_input": [{"freight_run_id": fr, "transit_run_id": tr, "forecast_run_id": fc, "volume": 1.0,
                           "growth_case": "central", "threshold_share": 0.005, "l_max_km": 600.0, "rho": 1.3,
                           "rent_brl_m2_month": 20.36, "truck_payload_kg": 15000.0, "load_factor": 0.7,
                           "min_trips_per_year": 156.0, "handling_per_parcel": 0.3, "first_mile_per_parcel": 1.0,
                           "n_commodities": 1, "n_hubs": 1, "n_routes": 1, "n_routes_excluded": 0,
                           "design_shipments": 3.06, "design_billable_kg": 8.16, "m0_cost": 50.0,
                           "observed_base_freight": 45.0, "n_checks": 14, "failed_checks": None}],
        "network_hub": [{"hub_id": "H_SP", "size": s, "city": "sao paulo", "state": "SP", "region_code": "SE",
                         "state_kg_share": 0.4, "area_m2": a, "fixed_cost": f, "capacity_parcels": k}
                        for s, a, f, k in (("S", 5000.0, 1.6e6, 3e6), ("L", 15000.0, 4.7e6, 9e6))],
        "network_lane": [{"origin_state": "SP", "hub_id": "H_SP", "gc_km": 10.0, "road_km": 12.3, "trip_cost": 253.0}],
        "network_commodity": [{"flow_id": "SP_010", "origin_state": "SP", "dest_cep3": "010", "dest_state": "SP",
                               "dest_region": "SE", "g": 1.02, "base_shipments": 3.0, "base_billable_kg": 8.0,
                               "base_actual_kg": 6.0, "base_freight_paid": 45.0, "n": 3.06, "w": 8.16,
                               "actual_kg": 6.12, "fallback": np.bool_(False), "handoff_imputed": False,
                               "unseen_region_parcels": 0.0}],
        "route_option": [{"flow_id": "SP_010", "route": "direct", "hub_id": None, "parcel_cost": 50.0, "km_oh": None,
                          "km_hd": None, "km_od": None, "tau_days": 0.0, **p, "in_range": True, "unseen_region": False},
                         {"flow_id": "SP_010", "route": "H_SP", "hub_id": "H_SP", "parcel_cost": 40.0, "km_oh": 10.0,
                          "km_hd": 5.0, "km_od": 12.0, "tau_days": 1.7, **p, "in_range": True, "unseen_region": False}]}
    run_id = ms.save_network_inputs(conn, rows, True, "all checks pass", root)
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.network_input WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.network_hub WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.network_lane WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.network_commodity WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.route_option WHERE run_id = %(r)s)""", {"r": run_id}).fetchone()
    assert counts == (1, 2, 1, 1, 2)
    assert conn.execute("SELECT command, status FROM model.run WHERE run_id = %s",
                        (run_id,)).fetchone() == ("inputs", "PASS")
    bad = {**rows, "route_option": [{**rows["route_option"][1], "route": "H_RJ"}]}
    with pytest.raises(psycopg.errors.CheckViolation):
        ms.save_network_inputs(conn, bad, True, "x", root)       # route must equal its hub


# ---- Phase 9 tables (step 16h): scenario / sensitivity storage and the database status rule ----

_METRICS = ("total_cost", "direct_cost", "last_leg_cost", "first_mile_handling_cost", "linehaul_cost", "fixed_cost",
            "cost_per_shipment", "cost_per_kg", "n_hubs_s", "n_hubs_l", "hub_vector", "hub_share_shipments",
            "hub_share_kg", "service_5", "service_7", "service_10", "service_14", "service_21", "delta_cost",
            "delta_cost_pct", "checks_passed")


def _summary(**kw):
    row = {"scenario_id": "S01_base", "volume_level": "scaled", "volume": 100.0, "model": "M1",
           "comparator_id": "S00_status_quo", "change_key": "hubs_allowed", "change_value": "true",
           "value_class": "Scenario", "status": "Optimal", "sol_status": 1, "mip_gap": None, "solve_seconds": 44.0,
           "total_cost": 920.0, "direct_cost": 400.0, "last_leg_cost": 300.0, "first_mile_handling_cost": 60.0,
           "linehaul_cost": 60.0, "fixed_cost": 100.0, "shipments": 90.0, "billable_kg": 900.0,
           "cost_per_shipment": 920.0 / 90, "cost_per_kg": 920.0 / 900, "n_hubs_s": 1, "n_hubs_l": 0,
           "hub_vector": "H:S", "hub_share_shipments": 60 / 90, "hub_share_kg": 600 / 900,
           "service_5": 0.5, "service_7": 0.6, "service_10": 0.7, "service_14": 0.8, "service_21": 0.9,
           "delta_cost": -380.0, "delta_cost_pct": -380 / 1300, "checks_passed": True, "note": None}
    row.update(kw)
    return row


def _unsolved(status, **kw):
    row = _summary(status=status, sol_status=None, **{c: None for c in _METRICS})
    row.update(kw)
    return row


def _point(**kw):
    row = {"sweep_id": "SW2", "point_no": 1, "parameter": "hub_fixed_cost_multiplier", "value": 0.25,
           "value_2": None, "volume": 100.0, "model": "M1", "d_days": None, "status": "Optimal", "sol_status": 1,
           "mip_gap": None, "solve_seconds": 40.0, "total_cost": 920.0, "direct_cost": 400.0, "last_leg_cost": 300.0,
           "first_mile_handling_cost": 60.0, "linehaul_cost": 60.0, "fixed_cost": 100.0, "n_hubs_s": 1,
           "n_hubs_l": 0, "hub_vector": "H:S", "hub_share_shipments": 0.6, "hub_share_kg": 0.6, "service_5": 0.5,
           "service_7": 0.6, "service_10": 0.7, "service_14": 0.8, "service_21": 0.9, "checks_passed": True,
           "note": None}
    row.update(kw)
    return row


def _refused(conn, table, run_id, row):
    """The database refuses the row; the savepoint keeps the test's transaction usable."""
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            ms.write_rows(conn, table, run_id, [row])


def test_phase9_commands_are_allowed(conn):
    root = project_root()
    for command in ("scenarios", "sensitivity"):
        run_id = ms.start_run(conn, command, root)
        assert conn.execute("SELECT command FROM model.run WHERE run_id = %s", (run_id,)).fetchone() == (command,)


def test_scenario_tables_store_a_solved_row_with_its_children(conn):
    run_id = ms.start_run(conn, "scenarios", project_root())
    key = {"scenario_id": "S01_base", "volume_level": "scaled"}
    assert ms.write_rows(conn, "scenario_summary", run_id, [_summary()]) == 1
    ms.write_rows(conn, "scenario_hub", run_id, [{**key, "hub_id": "H", "size": "S", "fixed_cost": 100.0,
                                                 "capacity_parcels": 100.0, "throughput_parcels": 60.0,
                                                 "throughput_kg": 600.0, "utilization": 0.6}])
    ms.write_rows(conn, "scenario_flow", run_id, [
        {**key, "flow_id": "k1", "route": "H", "hub_id": "H", "share": 1.0, "shipments": 60.0,
         "billable_kg": 600.0, "parcel_cost": 360.0},
        {**key, "flow_id": "k2", "route": "direct", "hub_id": None, "share": 1.0, "shipments": 30.0,
         "billable_kg": 300.0, "parcel_cost": 400.0}])
    ms.write_rows(conn, "scenario_linehaul", run_id, [{**key, "origin_state": "SP", "hub_id": "H", "trips": 1.2,
                                                      "billable_kg": 600.0, "truck_fill": 0.7, "trip_cost": 50.0,
                                                      "lane_cost": 60.0}])
    ms.write_rows(conn, "solution_check", run_id, [
        {"case_kind": "scenario", "case_id": "S01_base@scaled", "check_name": "1_objective_equals_cost_parts",
         "passed": True, "detail": None},
        {"case_kind": "robustness", "case_id": "pruning@scaled", "check_name": "same_hubs_cost_within_0.5pct",
         "passed": True, "detail": "-0.404%"}])
    ms.write_rows(conn, "param_snapshot", run_id, [
        {"param_key": "linehaul.load_factor", "value": 0.7, "low": 0.5, "high": 0.9, "unit": "share",
         "class": "ASM", "source": "x", "is_pointer": False},
        {"param_key": "linehaul.tariff", "value": None, "low": None, "high": None, "unit": "R$/km/axle",
         "class": "EXT", "source": "ANTT", "is_pointer": True},
        {"param_key": "solver.time_limit_s", "value": 600.0, "low": None, "high": None, "unit": "s",
         "class": "CFG", "source": "config/base.yaml", "is_pointer": False}])
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM model.scenario_summary WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.scenario_hub WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.scenario_flow WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.scenario_linehaul WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.solution_check WHERE run_id = %(r)s),
                  (SELECT count(*) FROM model.param_snapshot WHERE run_id = %(r)s)""", {"r": run_id}).fetchone()
    assert counts == (1, 1, 2, 1, 2, 3)


def test_database_refuses_costs_on_unsolved_rows(conn):
    run_id = ms.start_run(conn, "scenarios", project_root())
    ms.write_rows(conn, "scenario_summary", run_id, [_unsolved("Infeasible", scenario_id="S08_service_target",
                                                               model="M2")])
    _refused(conn, "scenario_summary", run_id, _unsolved("Infeasible", scenario_id="S10", total_cost=1.0))
    _refused(conn, "scenario_summary", run_id, _unsolved("NotSolved", scenario_id="S11", hub_vector=""))
    _refused(conn, "scenario_summary", run_id, _unsolved("NotApplicable", scenario_id="S06_busiest_hub_down",
                                                         volume_level="observed"))       # needs a note
    ms.write_rows(conn, "scenario_summary", run_id, [_unsolved(
        "NotApplicable", scenario_id="S06_busiest_hub_down", volume_level="observed",
        note="S01 opens no hub at the observed volume")])
    _refused(conn, "scenario_summary", run_id, _summary(scenario_id="S12", total_cost=921.0))   # parts sum to 920
    _refused(conn, "scenario_summary", run_id, _summary(scenario_id="S13", hub_vector=None))   # solved needs a vector
    assert conn.execute("SELECT count(*) FROM model.scenario_summary WHERE run_id = %s", (run_id,)).fetchone() == (2,)


def test_sensitivity_and_switch_points_follow_the_same_rules(conn):
    run_id = ms.start_run(conn, "sensitivity", project_root())
    ms.write_rows(conn, "sensitivity_point", run_id, [_point()])
    blank = {c: None for c in _METRICS if c not in ("cost_per_shipment", "cost_per_kg", "delta_cost", "delta_cost_pct")}
    ms.write_rows(conn, "sensitivity_point", run_id, [_point(point_no=2, value=0.5, status="Infeasible",
                                                             sol_status=-1, **blank)])
    _refused(conn, "sensitivity_point", run_id, _point(point_no=3, value=0.75, status="Infeasible", sol_status=-1,
                                                       **{**blank, "hub_vector": "H:S"}))
    _refused(conn, "sensitivity_point", run_id, _point(point_no=4, value=1.0, model="M2"))     # M2 needs d_days
    ms.write_rows(conn, "switch_point", run_id, [{"sweep_id": "SW2", "seq": 1, "value_2": None, "from_value": 0.25,
                                                  "to_value": 0.5, "from_hubs": "H:S", "to_hubs": ""}])
    _refused(conn, "switch_point", run_id, {"sweep_id": "SW2", "seq": 2, "value_2": None, "from_value": 0.5,
                                            "to_value": 0.75, "from_hubs": "H:S", "to_hubs": "H:S"})
    _refused(conn, "param_snapshot", run_id, {"param_key": "linehaul.load_factor", "value": 0.95, "low": 0.5,
                                              "high": 0.9, "unit": "share", "class": "ASM", "source": "x",
                                              "is_pointer": False})
