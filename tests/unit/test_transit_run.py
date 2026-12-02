"""hubnet.transit_run on simulated parcels: the rows fit-transit would store, and the gates."""
import numpy as np
import pandas as pd
import pytest

from hubnet import transit_model as tm, transit_run as tr

FIT_COLUMNS = ["fit_first_month", "fit_last_month", "window_months", "n_parcels", "distance_floor_km",
               "min_transit_days", "base_month", "r2_log", "trend_phi", "design_shift", "resid_month",
               "n_resid", "holdout_first_month", "holdout_last_month", "gate_a_pass", "gate_b_pass",
               "gate_c_pass"]
COEF_COLUMNS = ["term", "estimate", "std_error", "t_value", "p_value"]
EVAL_COLUMNS = ["model", "group_key", "group_value", "n_parcels", "mae_days"]
CAL_COLUMNS = ["group_key", "group_value", "d_days", "n_parcels", "share_pct", "predicted_pct",
               "observed_pct", "diff_pp", "gated", "passes"]
RESID_COLUMNS = ["rank", "resid"]
RANGE_COLUMNS = ["same_state", "n_parcels", "min_km", "max_km"]


def _mart(n=20000, seed=5, noise=0.4, speedup=0.3):
    """Mart-shaped parcels (Jan 2017 - Jul 2018, CN-69); deliveries get faster from Feb 2018."""
    rng = np.random.default_rng(seed)
    reg = np.array(["NE", "SE", "S"])
    o, d = rng.choice(reg, n), rng.choice(reg, n)
    same = (rng.random(n) < 0.3) & (o == d)
    date = pd.Timestamp("2017-01-01") + pd.to_timedelta(rng.integers(0, 576, n), "D")
    km = np.exp(rng.uniform(1, 8, n))
    ln_t = (0.5 + 0.3 * np.log(np.clip(km, 5, None)) - 0.4 * same
            - speedup * (date >= pd.Timestamp("2018-02-01")) + rng.normal(0, noise, n))
    return pd.DataFrame({"purchase_date": date.date, "origin_state": o, "dest_state": d,
                         "origin_region": o, "dest_region": d, "same_state": same,
                         "distance_km": km, "handoff_days": rng.uniform(0.5, 4, n),
                         "transit_days": np.exp(ln_t)})


@pytest.fixture(scope="module")
def result():
    return tr.run_transit(_mart())


def test_final_window_is_the_last_three_holdout_months():
    assert tr.TransitRunSpec().fit_months == ("2018-05", "2018-06", "2018-07")


def test_rows_match_the_model_table_columns(result):
    assert list(result.fit) == FIT_COLUMNS
    for rows, cols in ((result.coef, COEF_COLUMNS), (result.eval, EVAL_COLUMNS),
                       (result.calibration, CAL_COLUMNS), (result.resid, RESID_COLUMNS),
                       (result.range, RANGE_COLUMNS)):
        assert rows and all(list(r) == cols for r in rows)


def test_a_clean_run_passes_and_reports_every_group(result):
    assert result.gates == {"a": True, "b": True, "c": True} and result.passed
    assert result.note == "all gates pass"
    assert {(r["model"], r["group_key"]) for r in result.eval} == {
        ("T0", "all"), ("TM1", "all"), ("T0", "dest_region"), ("TM1", "dest_region")}
    assert len(result.calibration) == 5 * (1 + 3)                  # overall + 3 regions, 5 values of D
    assert all(isinstance(r["passes"], bool) for r in result.calibration)


def test_final_fit_shift_and_residuals_come_from_may_jul(result):
    f = result.fit
    assert (str(f["fit_first_month"]), str(f["fit_last_month"]), str(f["base_month"]),
            str(f["resid_month"])) == ("2018-05-01", "2018-07-01", "2018-05-01", "2018-07-01")
    frame = tm.prepare_transit(_mart())
    window = frame[frame["month"].isin(["2018-05", "2018-06", "2018-07"])]
    fit = tm.fit_tm1(window)
    expected = 2.0 * tm.month_shift(fit, "2018-07") - 1.0 * tm.month_shift(fit, "2018-06")
    assert f["design_shift"] == pytest.approx(expected) and f["trend_phi"] == 1.0
    resid = [r["resid"] for r in result.resid]
    assert f["n_resid"] == len(resid) == int((window["month"] == "2018-07").sum())
    assert resid == sorted(resid) and [r["rank"] for r in result.resid[:3]] == [1, 2, 3]


def test_a_failed_gate_is_reported_not_hidden():
    res = tr.run_transit(_mart(), tr.TransitRunSpec(gate_b_limit_pp=0.0))
    assert res.gates["b"] is False and not res.passed
    assert res.note == "failed gate(s): (b)" and res.fit["gate_b_pass"] is False
    assert len(res.resid) > 0                                       # results still produced


def test_missing_months_in_the_final_window_stop_the_run():
    mart = _mart()
    mart = mart[pd.to_datetime(mart["purchase_date"]).dt.strftime("%Y-%m") != "2018-07"]
    with pytest.raises(ValueError):
        tr.run_transit(mart)
