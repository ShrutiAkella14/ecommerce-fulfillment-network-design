"""hubnet.forecast: the four methods against hand-computed values (spec Sec. 19 test_ses_known,
test_holt_known) and against statsmodels as an independent cross-check."""
import numpy as np
import pytest

from hubnet import forecast as fc

Y = [10.0, 12.0, 14.0, 13.0, 15.0, 17.0]


def test_naive_and_ma3_are_flat():
    assert fc.naive(Y, 3).tolist() == [17.0, 17.0, 17.0]
    assert fc.moving_average(Y, 2).tolist() == [15.0, 15.0]           # (13 + 15 + 17) / 3


def test_ses_known():
    level, one_step = fc.ses_path(Y, 0.3)
    assert level.tolist() == pytest.approx([10.0, 10.6, 11.62, 12.034, 12.9238, 14.14666])
    assert np.isnan(one_step[0]) and one_step[1:].tolist() == pytest.approx([10.0, 10.6, 11.62, 12.034, 12.9238])
    assert fc.ses(Y, 2, 0.3).tolist() == pytest.approx([14.14666, 14.14666])


def test_holt_known():
    level, trend, one_step = fc.holt_path(Y, 0.5, 0.3)
    assert trend[0] == pytest.approx(1.0)                              # mean of 2, 2, -1
    assert level.tolist() == pytest.approx([10.0, 11.5, 13.325, 13.83875, 14.9698125, 16.539871875])
    assert trend.tolist() == pytest.approx([1.0, 1.15, 1.3525, 1.100875, 1.10993125, 1.2479696875])
    assert one_step[1:].tolist() == pytest.approx([11.0, 12.65, 14.6775, 14.939625, 16.07974375])
    assert fc.holt(Y, 2, 0.5, 0.3).tolist() == pytest.approx([17.7878415625, 19.03581125])


def test_ses_and_holt_match_statsmodels():
    try:
        import statsmodels.tsa.holtwinters as sm
    except Exception as exc:                                           # e.g. statsmodels/pandas mismatch
        pytest.skip(f"statsmodels Holt-Winters not importable: {exc}")
    y = np.array([791, 1731, 2622, 2395, 3672, 3230, 4014, 4332, 4273, 4616, 7518, 5680], dtype=float)
    _, one_step = fc.ses_path(y, 0.4)
    ref = sm.SimpleExpSmoothing(y[1:], initialization_method="known", initial_level=y[0]) \
            .fit(smoothing_level=0.4, optimized=False)
    assert one_step[1:] == pytest.approx(ref.fittedvalues)
    level, trend, one_step = fc.holt_path(y, 0.35, 0.2)
    ref = sm.Holt(y[1:], initialization_method="known", initial_level=y[0], initial_trend=trend[0]) \
            .fit(smoothing_level=0.35, smoothing_trend=0.2, optimized=False)
    assert one_step[1:] == pytest.approx(ref.fittedvalues)
    assert fc.holt(y, 3, 0.35, 0.2) == pytest.approx(ref.forecast(3))


def test_fitted_parameters_are_the_grid_minimum():
    rng = np.random.default_rng(1)
    y = 100 + 5 * np.arange(15) + rng.normal(0, 8, 15)
    a = fc.fit_ses(y)
    best = min(fc.one_step_sse(y, fc.ses_path(y, g)[1]) for g in fc.GRID)
    assert a in fc.GRID and fc.one_step_sse(y, fc.ses_path(y, a)[1]) == best
    a, b = fc.fit_holt(y)
    best = min(fc.one_step_sse(y, fc.holt_path(y, ga, gb)[2]) for ga in fc.GRID for gb in fc.GRID)
    assert fc.one_step_sse(y, fc.holt_path(y, a, b)[2]) == best


def test_forecast_returns_parameters_and_rejects_bad_input():
    f, p = fc.forecast("holt", Y, 3)
    assert len(f) == 3 and set(p) == {"alpha", "beta"}
    f, p = fc.forecast("naive", Y, 1)
    assert f.tolist() == [17.0] and p == {}
    with pytest.raises(ValueError):
        fc.forecast("winters", Y, 1)
    with pytest.raises(ValueError):
        fc.moving_average([1.0, 2.0], 1)                               # MA(3) needs 3 points
    with pytest.raises(ValueError):
        fc.holt_path([1.0, 2.0, 3.0], 0.5, 0.5)                        # Holt needs 4 points
    with pytest.raises(ValueError):
        fc.naive([1.0, np.nan], 1)
    with pytest.raises(ValueError):
        fc.naive(Y, 0)


# --- piece 2: rolling origin, metrics, selection ------------------------------------------

import pandas as pd  # noqa: E402

MONTHS = pd.period_range("2017-01", "2018-07", freq="M").astype(str)      # 19 months (CN-67)


def _series19(seed=0):
    rng = np.random.default_rng(seed)
    return pd.Series(1000 + 40 * np.arange(19) + rng.normal(0, 60, 19), index=MONTHS)


def test_matched_windows_give_7_6_5_pairs_identical_across_methods():
    ev = fc.rolling_origin(_series19(), "2017-12", "2018-07")
    assert ev.groupby("h")["origin"].nunique().to_dict() == {1: 7, 2: 6, 3: 5}
    pairs = {(m, h): set(zip(d["origin"], d["target"])) for (m, h), d in ev.groupby(["method", "h"])}
    for h in (1, 2, 3):
        assert len({frozenset(pairs[(m, h)]) for m in fc.METHODS}) == 1
    assert ev["target"].max() == "2018-07" and ev["origin"].min() == "2017-12"


def test_no_leakage_train_before_target_and_later_data_ignored():
    y = _series19()
    ev = fc.rolling_origin(y, "2017-12", "2018-07")
    assert (pd.PeriodIndex(ev["train_last"], freq="M") < pd.PeriodIndex(ev["target"], freq="M")).all()
    assert (ev["train_last"] == ev["origin"]).all()
    changed = y.copy()
    changed.loc["2018-03":] = changed.loc["2018-03":] * 5                # change only later months
    ev2 = fc.rolling_origin(changed, "2017-12", "2018-07")
    early = ev["origin"] <= "2018-02"
    assert ev.loc[early, "forecast"].tolist() == pytest.approx(ev2.loc[early, "forecast"].tolist())


def test_mase_and_metrics_known():
    assert fc.naive_scale([10.0, 12.0, 14.0, 13.0]) == pytest.approx(5 / 3)
    ev = pd.DataFrame({"method": "naive", "h": 1, "actual": [16.0, 10.0], "forecast": [13.0, 12.0],
                       "error": [-3.0, 2.0], "scale": [5 / 3, 2.0]})
    m = fc.metrics(ev).iloc[0]
    assert m["n_pairs"] == 2 and m["mae"] == pytest.approx(2.5) and m["bias"] == pytest.approx(-0.5)
    assert m["rmse"] == pytest.approx(np.sqrt(6.5))
    assert m["mape_pct"] == pytest.approx(100 * (3 / 16 + 2 / 10) / 2)
    assert m["mase"] == pytest.approx((3 / (5 / 3) + 2 / 2.0) / 2)       # (1.8 + 1.0) / 2 = 1.4


def test_selection_rule_and_naive_fallback():
    def table(values):
        return pd.DataFrame([{"method": m, "h": h, "mase": v} for m, v in values.items() for h in (1, 2, 3)])
    assert fc.select_method(table({"naive": 1.0, "ma3": 0.9, "ses": 0.8, "holt": 0.95}))[0] == "ses"
    assert fc.select_method(table({"naive": 1.0, "ma3": 1.2, "ses": 1.1, "holt": 1.05}))[0] == "naive"
    assert fc.select_method(table({"naive": 1.0, "ma3": 0.7, "ses": 0.7, "holt": 0.9}))[0] == "ma3"   # tie


def test_rolling_origin_rejects_gaps_and_bad_windows():
    y = _series19().drop("2018-02")
    with pytest.raises(ValueError):
        fc.rolling_origin(y, "2017-12", "2018-07")
    with pytest.raises(ValueError):
        fc.rolling_origin(_series19(), "2018-07", "2018-07")
