"""hubnet.freight_run on simulated parcels: the rows fit-freight would store, and the gates."""
import numpy as np
import pandas as pd
import pytest

from hubnet import freight_run as fr

FIT_COLUMNS = ["fit_first_month", "fit_last_month", "window_months", "n_parcels", "n_below_min_freight",
               "weight_col", "min_freight", "distance_floor_km", "distance_knots_km", "base_month",
               "r2_log", "design_level_factor", "level_first_month", "level_last_month",
               "holdout_first_month", "holdout_last_month", "gate_a_pass", "gate_b_pass", "gate_c_pass"]
COEF_COLUMNS = ["term", "estimate", "std_error", "t_value", "p_value"]
EVAL_COLUMNS = ["model", "group_key", "group_value", "n_parcels", "share_of_spend_pct", "mae",
                "total_error_pct", "gated", "passes"]
RANGE_COLUMNS = ["same_state", "n_parcels", "min_km", "max_km"]


def _mart(n=15000, seed=3, late_slope=0.3, noise=0.15):
    """Mart-shaped parcels (Jan 2017 - Jul 2018, CN-69) whose price curve changes from Feb 2018."""
    rng = np.random.default_rng(seed)
    reg = np.array(["NE", "SE", "S"])
    o, d = rng.choice(reg, n), rng.choice(reg, n)
    same = (rng.random(n) < 0.3) & (o == d)
    date = pd.Timestamp("2017-01-01") + pd.to_timedelta(rng.integers(0, 576, n), "D")
    kg = np.exp(rng.uniform(-2, 3, n))
    km = np.exp(rng.uniform(1, 8, n))
    late = date >= pd.Timestamp("2018-02-01")
    ln_km = np.log(np.clip(km, 5, None))
    ln_f = (1.0 + 0.2 * np.log(kg) + 0.15 * ln_km - 0.3 * same + late * (0.2 + late_slope * (ln_km - np.log(300)))
            + rng.normal(0, noise, n))
    return pd.DataFrame({"purchase_date": date.date, "origin_state": o, "dest_state": d,
                         "origin_region": o, "dest_region": d, "same_state": same, "n_items": 1,
                         "actual_kg": kg, "billable_kg": kg * 1.5, "distance_km": km,
                         "freight_paid": np.exp(ln_f)})


@pytest.fixture(scope="module")
def result():
    return fr.run_freight(_mart())


def test_final_window_is_the_last_three_holdout_months():
    assert fr.FreightRunSpec().fit_months == ("2018-05", "2018-06", "2018-07")
    assert fr.FreightRunSpec(window_months=6).fit_months[0] == "2018-02"


def test_rows_match_the_model_table_columns(result):
    assert list(result.fit) == FIT_COLUMNS
    assert all(list(r) == COEF_COLUMNS for r in result.coef)
    assert all(list(r) == EVAL_COLUMNS for r in result.eval)
    assert all(list(r) == RANGE_COLUMNS for r in result.range)


def test_a_clean_run_passes_all_gates_and_says_so(result):
    assert result.gates == {"a": True, "b": True, "c": True} and result.passed
    assert result.note == "all gates pass"
    assert [r["model"] for r in result.eval[:2]] == ["B0", "FM1"]
    assert {r["group_key"] for r in result.eval} == {"all", "dest_region", "origin_region", "km_band"}


def test_final_fit_uses_may_jul_and_recovers_the_weight_elasticity(result):
    f = result.fit
    assert (str(f["fit_first_month"]), str(f["fit_last_month"]), str(f["base_month"])) == \
           ("2018-05-01", "2018-07-01", "2018-05-01")
    coef = {r["term"]: r for r in result.coef}
    assert coef["ln_kg"]["estimate"] == pytest.approx(0.2, abs=0.02)
    assert coef["ln_kg"]["std_error"] > 0
    assert f["design_level_factor"] > 0 and f["distance_knots_km"] == [100, 300, 1000]
    assert {r["same_state"] for r in result.range} == {True, False}
    assert all(5.0 <= r["min_km"] <= r["max_km"] for r in result.range)


def test_a_failed_gate_is_reported_not_hidden():
    res = fr.run_freight(_mart(), fr.FreightRunSpec(gate_b_limit_pct=0.0))
    assert res.gates["b"] is False and not res.passed
    assert res.note == "failed gate(s): (b)"
    assert res.fit["gate_b_pass"] is False and len(res.coef) > 0     # results still produced


def test_missing_months_in_the_final_window_stop_the_run():
    mart = _mart()
    mart = mart[pd.to_datetime(mart["purchase_date"]).dt.strftime("%Y-%m") != "2018-07"]
    with pytest.raises(ValueError):
        fr.run_freight(mart)
