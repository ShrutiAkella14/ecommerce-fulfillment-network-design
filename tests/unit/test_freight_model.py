"""Unit tests for hubnet.freight_model on small hand-built and simulated tables."""
import numpy as np
import pandas as pd
import pytest

from hubnet import freight_model as fm


def _row(**kw):
    base = {"purchase_date": "2017-06-01", "origin_state": "SP", "dest_state": "RJ",
            "origin_region": "SE", "dest_region": "SE", "same_state": False, "n_items": 1,
            "actual_kg": 1.0, "billable_kg": 2.0, "distance_km": 400.0, "freight_paid": 20.0}
    base.update(kw)
    return base


def _simulated(n=4000, noise=0.0, seed=7, step=0.0, late_km_slope=0.0):
    """Parcels whose log freight follows the FM1 equation with known coefficients.

    step adds a price-level jump from Mar 2018 on; parcels also get 30% lighter then,
    so a model without month effects would mix the two. late_km_slope adds extra distance
    elasticity from Mar 2018 on: a price rise that is not uniform across distances.
    """
    rng = np.random.default_rng(seed)
    o_reg = rng.choice(["NE", "SE", "S"], n)
    d_reg = rng.choice(["NE", "SE", "S"], n)
    same = (rng.random(n) < 0.3) & (o_reg == d_reg)
    df = pd.DataFrame({
        "purchase_date": pd.Timestamp("2017-01-01") + pd.to_timedelta(rng.integers(0, 600, n), "D"),
        "origin_state": o_reg, "dest_state": d_reg, "origin_region": o_reg, "dest_region": d_reg,
        "same_state": same, "n_items": rng.integers(1, 6, n),
        "actual_kg": np.exp(rng.uniform(-2, 3, n)), "distance_km": np.exp(rng.uniform(2, 8, n)),
    })
    late = df["purchase_date"] >= "2018-03-01"
    df.loc[late, "actual_kg"] *= 0.7
    df["billable_kg"] = df["actual_kg"] * 1.5
    region_effect = {"NE": 0.0, "S": 0.10, "SE": -0.20}
    ln_km = np.log(df["distance_km"].clip(lower=5))
    ln_f = (1.0 + 0.2 * np.log(df["billable_kg"]) + 0.15 * ln_km
            + 0.05 * (ln_km - np.log(300)).clip(lower=0) + 0.1 * (ln_km - np.log(1000)).clip(lower=0)
            - 0.3 * df["same_state"] + df["origin_region"].map(region_effect)
            + 2 * df["dest_region"].map(region_effect) + 0.6 * np.log(df["n_items"])
            + step * late + late_km_slope * late * (ln_km - np.log(300))
            + rng.normal(0, noise, n))
    df["freight_paid"] = np.exp(ln_f)
    return df


def test_prepare_applies_both_floors_and_counts_exclusions():
    df = pd.DataFrame([_row(distance_km=0.0), _row(distance_km=3.0), _row(distance_km=50.0),
                       _row(freight_paid=0.01), _row(freight_paid=0.99)])
    before = df.copy(deep=True)
    p = fm.prepare(df)
    pd.testing.assert_frame_equal(df, before)
    assert p.n_input == 5 and p.n_below_min_freight == 2 and len(p.frame) == 3
    assert list(p.frame["model_km"]) == [5.0, 5.0, 50.0]
    assert p.frame["ln_km"].iloc[0] == pytest.approx(np.log(5.0))
    assert list(p.frame["model_kg"]) == [2.0, 2.0, 2.0]


def test_prepare_uses_the_chosen_weight_and_rejects_bad_input():
    df = pd.DataFrame([_row()])
    assert fm.prepare(df, fm.FreightSpec(weight_col="actual_kg")).frame["model_kg"].iloc[0] == 1.0
    with pytest.raises(ValueError, match="weight_col"):
        fm.prepare(df, fm.FreightSpec(weight_col="volume"))
    with pytest.raises(ValueError, match="missing columns"):
        fm.prepare(df.drop(columns="distance_km"))
    with pytest.raises(ValueError, match="> 0"):
        fm.prepare(pd.DataFrame([_row(billable_kg=0.0)]))
    with pytest.raises(ValueError, match="n_items"):
        fm.prepare(pd.DataFrame([_row(n_items=0)]))


def test_prepare_builds_continuous_distance_hinges():
    f = fm.prepare(pd.DataFrame([_row(distance_km=50.0), _row(distance_km=500.0)])).frame
    assert list(f["ln_km_over_100"]) == pytest.approx([0.0, np.log(5.0)])
    assert list(f["ln_km_over_300"]) == pytest.approx([0.0, np.log(500 / 300)])
    assert list(f["ln_km_over_1000"]) == pytest.approx([0.0, 0.0])


def test_time_split_puts_the_boundary_day_in_holdout_and_never_overlaps():
    df = pd.DataFrame([_row(purchase_date="2018-04-30"), _row(purchase_date="2018-05-01"),
                       _row(purchase_date="2018-08-29")])
    train, hold = fm.time_split(fm.prepare(df).frame, "2018-05-01")
    assert len(train) == 1 and len(hold) == 2
    assert train["purchase_date"].max() < hold["purchase_date"].min()
    with pytest.raises(ValueError, match="empty"):
        fm.time_split(fm.prepare(df).frame, "2019-01-01")


def test_b0_is_a_ratio_of_sums_with_region_and_national_fallback():
    train = fm.prepare(pd.DataFrame([
        _row(billable_kg=1.0, freight_paid=10.0),                     # SP>RJ 10 R$/kg
        _row(billable_kg=4.0, freight_paid=20.0),                     # SP>RJ  5 R$/kg
        _row(origin_state="MG", dest_state="SP", billable_kg=2.0, freight_paid=8.0),
        _row(origin_state="BA", dest_state="CE", origin_region="NE", dest_region="NE",
             billable_kg=1.0, freight_paid=12.0),
    ])).frame
    b0 = fm.fit_b0(train)
    assert b0.lane_rate[("SP", "RJ")] == pytest.approx(30 / 5)       # not (10 + 5) / 2
    new = fm.prepare(pd.DataFrame([
        _row(billable_kg=2.0),                                        # seen lane
        _row(origin_state="ES", dest_state="RJ", billable_kg=2.0),    # unseen lane, SE>SE seen
        _row(origin_state="AM", dest_state="PA", origin_region="N", dest_region="N",
             billable_kg=2.0),                                        # nothing seen: national
    ])).frame
    pred = fm.predict_b0(b0, new)
    assert pred.tolist() == pytest.approx([12.0, 2 * 38 / 7, 2 * 50 / 8])


def test_fm1_recovers_known_coefficients_through_a_price_step():
    fit = fm.fit_fm1(fm.prepare(_simulated(step=0.3)).frame)
    p = fit.result.params
    assert p["ln_kg"] == pytest.approx(0.2, abs=1e-9)
    assert p["ln_km"] == pytest.approx(0.15, abs=1e-9)
    assert p["same_state"] == pytest.approx(-0.3, abs=1e-9)
    assert p["ln_items"] == pytest.approx(0.6, abs=1e-9)
    assert p["C(dest_region)[T.SE]"] == pytest.approx(-0.4, abs=1e-9)
    assert p["C(month)[T.2018-03]"] - p["C(month)[T.2018-02]"] == pytest.approx(0.3, abs=1e-9)
    assert fit.base_month == "2017-01"
    assert fit.knots_km == (100, 300, 1000)
    assert fm.distance_elasticities(fit).tolist() == pytest.approx([0.15, 0.15, 0.20, 0.30], abs=1e-9)
    assert list(fm.distance_elasticities(fit).index) == ["0-100 km", "100-300 km", "300-1000 km",
                                                         "1000+ km"]


def test_shape_is_continuous_across_a_distance_break():
    fit = fm.fit_fm1(fm.prepare(_simulated()).frame)
    shape = fm.predict_fm1_shape(fit, fm.prepare(pd.DataFrame([_row(distance_km=999.999),
                                                               _row(distance_km=1000.001)])).frame)
    assert shape[1] / shape[0] == pytest.approx(1.0, abs=1e-6)


def test_many_items_scale_as_a_power_not_an_exponential():
    fit = fm.fit_fm1(fm.prepare(_simulated()).frame)
    shape = fm.predict_fm1_shape(fit, fm.prepare(pd.DataFrame([_row(n_items=1), _row(n_items=20)])).frame)
    assert shape[1] / shape[0] == pytest.approx(20 ** 0.6, rel=1e-9)  # about 6x, not 98x


def test_shape_ignores_the_purchase_month_of_the_parcel():
    fit = fm.fit_fm1(fm.prepare(_simulated(step=0.3)).frame)
    two = fm.prepare(pd.DataFrame([_row(purchase_date="2017-05-01"),
                                   _row(purchase_date="2019-06-01")])).frame  # unseen month
    shape = fm.predict_fm1_shape(fit, two)
    assert shape[0] == pytest.approx(shape[1], rel=1e-12)


def test_level_factor_matches_totals():
    assert fm.level_factor(pd.Series([10.0, 30.0]), pd.Series([5.0, 15.0])) == pytest.approx(2.0)
    with pytest.raises(ValueError, match="positive"):
        fm.level_factor(pd.Series([1.0]), pd.Series([0.0]))


def test_carry_forward_uses_only_the_previous_month():
    frame = fm.prepare(pd.DataFrame([
        _row(purchase_date="2018-04-10", freight_paid=30.0),
        _row(purchase_date="2018-04-20", freight_paid=10.0),
        _row(purchase_date="2018-05-05", freight_paid=99.0),
        _row(purchase_date="2018-06-05", freight_paid=50.0),
    ])).frame
    base = pd.Series([10.0, 10.0, 20.0, 20.0])
    levels = fm.monthly_levels(frame, base)
    assert levels.to_dict() == pytest.approx({"2018-04": 2.0, "2018-05": 4.95, "2018-06": 2.5})
    pred = fm.carry_forward(frame, base, ["2018-05", "2018-06"])
    assert pred.tolist() == pytest.approx([20.0 * 2.0, 20.0 * 4.95])     # May uses April only
    with pytest.raises(ValueError, match="2018-03"):
        fm.carry_forward(frame, base, ["2018-04"])


def test_fm1_beats_b0_one_month_ahead_through_a_price_step():
    frame = fm.prepare(_simulated(noise=0.2, step=0.3)).frame
    train, hold = fm.time_split(frame, "2018-05-01")
    months = sorted(hold["month"].unique())
    b0 = fm.carry_forward(frame, fm.predict_b0(fm.fit_b0(train), frame), months)
    fm1 = fm.carry_forward(frame, fm.predict_fm1_shape(fm.fit_fm1(train), frame), months)
    actual = frame.loc[fm1.index, "freight_paid"]
    s_b0, s_fm1 = fm.score(actual, b0), fm.score(actual, fm1)
    assert s_fm1["mae"] < s_b0["mae"]
    assert abs(s_fm1["total_error_pct"]) < 5


def test_rolling_forecast_never_uses_the_target_month():
    df = pd.DataFrame([_row(purchase_date="2018-03-10", billable_kg=1.0, freight_paid=6.0),
                       _row(purchase_date="2018-04-10", billable_kg=1.0, freight_paid=10.0),
                       _row(purchase_date="2018-05-10", billable_kg=2.0, freight_paid=20.0)])
    frame = fm.prepare(df).frame
    one = fm.rolling_forecast(frame, ["2018-05"], window_months=1, model="b0")
    assert one.tolist() == pytest.approx([20.0])                  # April rate 10 x 2 kg
    allm = fm.rolling_forecast(frame, ["2018-05"], window_months=None, model="b0")
    assert allm.tolist() == pytest.approx([20.0])                 # level re-anchored on April
    frame.loc[2, "freight_paid"] = 9999.0                         # change only the target month
    assert fm.rolling_forecast(frame, ["2018-05"], 1, "b0").tolist() == pytest.approx([20.0])
    with pytest.raises(ValueError, match="2018-02"):
        fm.rolling_forecast(frame, ["2018-03"], 3, "b0")
    with pytest.raises(ValueError, match="model"):
        fm.rolling_forecast(frame, ["2018-05"], 1, "lm")


def test_short_window_tracks_a_price_curve_that_changes():
    frame = fm.prepare(_simulated(n=12000, noise=0.1, late_km_slope=0.3)).frame
    months = ["2018-06", "2018-07", "2018-08"]
    long_legs = frame["model_km"] > 1000

    def long_leg_error(window):
        pred = fm.rolling_forecast(frame, months, window)
        a = frame.loc[pred.index, "freight_paid"]
        sel = long_legs[pred.index]
        return abs(100 * (pred[sel].sum() / a[sel].sum() - 1))

    assert long_leg_error(3) < 3 < long_leg_error(None)


def test_bias_table_gates_only_large_groups():
    frame = pd.DataFrame({"dest_region": ["SE", "SE", "NE", "N"],
                          "freight_paid": [50.0, 30.0, 16.0, 4.0]})
    pred = pd.Series([55.0, 33.0, 20.0, 6.0])       # SE +10%, NE +25%, N +50%
    t = fm.bias_table(frame, pred, "dest_region")
    assert t.loc["SE", "total_error_pct"] == pytest.approx(10.0)
    assert bool(t.loc["SE", "passes"])               # exactly at the limit
    assert bool(t.loc["NE", "gated"]) and not bool(t.loc["NE", "passes"])
    assert t.loc["N", "share_of_spend_pct"] == pytest.approx(4.0)
    assert not bool(t.loc["N", "gated"]) and bool(t.loc["N", "passes"])


def test_score_and_r2_log_known_values():
    s = fm.score(pd.Series([10.0, 20.0]), pd.Series([12.0, 18.0]))
    assert s == pytest.approx({"n": 2, "mae": 2.0, "rmse": 2.0, "mape_pct": 15.0,
                               "bias": 0.0, "total_error_pct": 0.0})
    assert fm.r2_log(pd.Series([1.0, np.e, np.e ** 2]), pd.Series([0.0, 1.0, 2.0])) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        fm.score(pd.Series([1.0]), pd.Series([1.0, 2.0]))
