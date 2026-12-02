"""Unit tests for hubnet.transit_model on hand-built and simulated parcels."""
import numpy as np
import pandas as pd
import pytest

from hubnet import transit_model as tm


def _row(**kw):
    base = {"purchase_date": "2018-04-10", "origin_state": "SP", "dest_state": "RJ",
            "origin_region": "SE", "dest_region": "SE", "same_state": False,
            "distance_km": 400.0, "handoff_days": 2.0, "transit_days": 6.0}
    base.update(kw)
    return base


def _simulated(n=12000, noise=0.0, seed=11, speedup=0.0, monthly_trend=0.0):
    """Parcels with ln(transit) = 0.5 + 0.3 ln km - 0.4 same_state + region effects + noise;
    from Mar 2018 deliveries get faster by `speedup` on the log scale, and by a further
    `monthly_trend` for every month after Feb 2018."""
    rng = np.random.default_rng(seed)
    reg = np.array(["NE", "SE", "S"])
    o, d = rng.choice(reg, n), rng.choice(reg, n)
    same = (rng.random(n) < 0.3) & (o == d)
    date = pd.Timestamp("2017-01-01") + pd.to_timedelta(rng.integers(0, 606, n), "D")
    km = np.exp(rng.uniform(1, 8, n))
    effect = {"NE": 0.2, "S": 0.1, "SE": 0.0}
    ln_t = (0.5 + 0.3 * np.log(np.clip(km, 5, None)) - 0.4 * same
            + pd.Series(d).map(effect).to_numpy() - speedup * (date >= pd.Timestamp("2018-03-01"))
            - monthly_trend * np.clip((date.year - 2018) * 12 + date.month - 2, 0, None)
            + rng.normal(0, noise, n))
    return pd.DataFrame({"purchase_date": date.date, "origin_state": o, "dest_state": d,
                         "origin_region": o, "dest_region": d, "same_state": same,
                         "distance_km": km, "handoff_days": rng.uniform(0.5, 4, n),
                         "transit_days": np.exp(ln_t)})


def test_prepare_applies_the_floors_and_builds_total_days():
    f = tm.prepare_transit(pd.DataFrame([_row(distance_km=0.0, transit_days=0.1),
                                         _row(distance_km=50.0, transit_days=3.0)]))
    assert list(f["model_km"]) == [5.0, 50.0]
    assert f["ln_t"].iloc[0] == pytest.approx(np.log(0.25))
    assert list(f["total_days"]) == pytest.approx([2.1, 5.0])
    assert list(f["month"]) == ["2018-04", "2018-04"]


def test_prepare_rejects_missing_or_negative_durations():
    with pytest.raises(ValueError, match="present"):
        tm.prepare_transit(pd.DataFrame([_row(transit_days=None)]))
    with pytest.raises(ValueError, match=">= 0"):
        tm.prepare_transit(pd.DataFrame([_row(handoff_days=-1.0)]))
    with pytest.raises(ValueError, match="missing columns"):
        tm.prepare_transit(pd.DataFrame([_row()]).drop(columns="handoff_days"))


def test_t0_is_a_lane_median_with_fallbacks():
    train = tm.prepare_transit(pd.DataFrame([
        _row(transit_days=2.0), _row(transit_days=4.0), _row(transit_days=9.0),
        _row(origin_state="BA", dest_state="CE", origin_region="NE", dest_region="NE", transit_days=10.0)]))
    t0 = tm.fit_t0(train)
    new = tm.prepare_transit(pd.DataFrame([
        _row(), _row(origin_state="MG", dest_state="RJ"),
        _row(origin_state="AM", dest_state="PA", origin_region="N", dest_region="N")]))
    assert tm.predict_t0(t0, new).tolist() == [4.0, 4.0, 6.5]   # lane, SE>SE region, national


def test_tm1_recovers_coefficients_through_a_speedup():
    fit = tm.fit_tm1(tm.prepare_transit(_simulated(speedup=0.3)))
    p = fit.result.params
    assert p["ln_km"] == pytest.approx(0.3, abs=1e-9)
    assert p["same_state"] == pytest.approx(-0.4, abs=1e-9)
    assert p["C(dest_region)[T.SE]"] == pytest.approx(-0.2, abs=1e-9)
    assert tm.month_shift(fit, "2018-03") - tm.month_shift(fit, "2018-02") == pytest.approx(-0.3, abs=1e-9)
    assert tm.month_shift(fit, fit.base_month) == 0.0
    with pytest.raises(ValueError, match="not in this fit"):
        tm.month_shift(fit, "2019-01")


def test_probability_uses_the_empirical_residuals_and_the_handoff():
    fit = tm.TM1Fit(result=None, base_month="2018-01", resid=np.array([-1.0, 0.0, 1.0]))
    mu = pd.Series([np.log(5.0)] * 3)
    handoff = pd.Series([1.0, 1.0, 7.0])
    p = tm.prob_total_within(fit, mu, handoff, 6.0)
    assert p.tolist() == pytest.approx([2 / 3, 2 / 3, 0.0])        # room 5 days -> resid <= 0; none
    assert tm.median_days(fit, mu).tolist() == pytest.approx([5.0] * 3)
    assert tm.ecdf(np.array([1.0, 2.0, 3.0]), [0.5, 2.0, 9.0]).tolist() == pytest.approx([0, 2 / 3, 1])


def test_rolling_transit_never_uses_the_target_month():
    frame = tm.prepare_transit(_simulated(noise=0.3, speedup=0.3))
    months = ["2018-06", "2018-07"]
    before = tm.rolling_transit(frame, months, 3)
    changed = frame.copy()
    changed.loc[changed["month"] == "2018-07", ["transit_days", "ln_t"]] = [99.0, np.log(99.0)]
    after = tm.rolling_transit(changed, months, 3)
    pd.testing.assert_frame_equal(before, after)
    with pytest.raises(ValueError, match="2016-12"):
        tm.rolling_transit(frame, ["2017-01"], 3)
    with pytest.raises(ValueError, match="2018-04"):
        tm.rolling_transit(frame, ["2018-06"], 1)                   # window too short for the trend


def test_rolling_three_months_is_calibrated_through_a_speedup():
    frame = tm.prepare_transit(_simulated(n=20000, noise=0.4, speedup=0.3))
    pred = tm.rolling_transit(frame, ["2018-05", "2018-06", "2018-07", "2018-08"], 3)
    cal = tm.calibration_table(frame, pred)
    assert len(cal) == 5 and cal["passes"].all()
    assert cal["diff_pp"].abs().max() < 2.5
    allm = tm.rolling_transit(frame, ["2018-05", "2018-06", "2018-07", "2018-08"], None)
    a = frame.loc[pred.index, "transit_days"]
    assert np.mean(np.abs(pred["tm1_days"] - a)) <= 1.05 * np.mean(np.abs(pred["t0_days"] - a))
    assert set(allm.columns) == {"t0_days", "tm1_days", "p_5", "p_7", "p_10", "p_14", "p_21"}


def test_damped_trend_halves_the_lag_behind_a_steady_speedup():
    frame = tm.prepare_transit(_simulated(n=24000, noise=0.05, monthly_trend=0.1))
    months = ["2018-05", "2018-06", "2018-07", "2018-08"]

    def lag(phi):
        pred = tm.rolling_transit(frame, months, 3, phi=phi)
        return float(np.mean(np.log(pred["tm1_days"]) - frame.loc[pred.index, "ln_t"]))

    assert lag(0.0) == pytest.approx(0.10, abs=0.01)              # one month behind
    assert lag(0.5) == pytest.approx(0.05, abs=0.01)              # half a month behind
    assert lag(1.0) == pytest.approx(0.00, abs=0.01)              # on a perfectly steady trend


def test_residuals_can_come_from_a_single_month():
    frame = tm.prepare_transit(_simulated(noise=0.3))
    train = frame[frame["month"].isin(["2018-03", "2018-04"])]
    fit = tm.fit_tm1(train)
    one = tm.with_month_residuals(fit, train, "2018-04")
    assert len(one.resid) == int((train["month"] == "2018-04").sum())
    assert np.all(np.diff(one.resid) >= 0)
    assert tm.carried_shift(fit, "2018-04", "2018-03", 0.5) == pytest.approx(
        1.5 * tm.month_shift(fit, "2018-04") - 0.5 * tm.month_shift(fit, "2018-03"))
    with pytest.raises(ValueError, match="2017-01"):
        tm.with_month_residuals(fit, train, "2017-01")


def test_calibration_table_gates_only_large_groups():
    frame = pd.DataFrame({"dest_region": ["SE"] * 19 + ["N"], "total_days": [3.0] * 19 + [30.0]})
    pred = pd.DataFrame({f"p_{d}": [0.9] * 19 + [0.9] for d in (5,)})
    t = tm.calibration_table(frame, pred, "dest_region", limit_pp=10.0, min_share_pct=10.0, d_values=(5,))
    se = t[t["group_value"] == "SE"].iloc[0]
    n = t[t["group_value"] == "N"].iloc[0]
    assert se["predicted_pct"] == pytest.approx(90.0) and se["observed_pct"] == pytest.approx(100.0)
    assert bool(se["gated"]) and bool(se["passes"])             # -10 points: exactly at the limit
    assert n["share_pct"] == pytest.approx(5.0) and not bool(n["gated"]) and bool(n["passes"])
