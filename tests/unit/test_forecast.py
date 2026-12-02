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
