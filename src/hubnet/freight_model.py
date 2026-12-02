"""Freight-cost model (spec Sec. 10): baseline B0 and log-log regression FM1.

Purpose: price any parcel leg (today's direct legs and a hub's final leg) on one scale
learned from the freight customers actually paid. Everything here is pure: it takes a
DataFrame shaped like mart.shipment_model_frame and returns new objects, so it can be
tested without a database. Loading, gates and writing results come in later pieces.

Approved rules (change notes CN-52 to CN-59):
  * model distance = max(great-circle km, 5 km); below 5 km price per kg does not move
    with distance, and ln(0 km) is undefined.
  * parcels paying under R$ 1.00 are left out of fitting and scoring (promotions or
    subsidies, not shipping prices) and counted, never silently dropped.
  * items enter as ln(n_items), not n_items: a straight-line term fitted on 1-3 item
    parcels priced a 20-item parcel at about 98x what was paid.
  * price level (CN-55): freight prices rose about 10% in Mar 2018 and 20% in Jun 2018 for
    the same weight and distance. FM1 gets one effect per purchase month, so the shape
    (elasticities) is estimated free of that drift. Predictions are shape x a level
    factor in R$ (actual total / shape total of a reference set of parcels). Validation
    carries the level of month t-1 forward to month t, using only past data. The level
    factor also does the job of Duan smearing: it makes predicted totals match actuals.
  * distance (CN-58): ln(km) is piecewise linear with breaks at 100, 300 and 1000 km:
    continuous, with its own elasticity in each range. This alone did not remove the
    distance bias, because the bias came from time (CN-59), not from the curve's shape.
  * rolling window (CN-59): the 2018 price rise was not uniform (0-100 km legs barely
    moved, 1000-2000 km and North-East deliveries rose most), so a fit dominated by 2017
    carries the old price curve. rolling_forecast refits on the latest few months before
    each target month and re-anchors the level on the month before it.
  * gate (c) (CN-57): a region or distance band fails if its total error is beyond +-10%
    and it carries at least 5% of the freight spend scored; smaller groups are reported.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

REQUIRED = ["purchase_date", "origin_state", "dest_state", "origin_region", "dest_region",
            "same_state", "n_items", "actual_kg", "billable_kg", "distance_km", "freight_paid"]
WEIGHT_COLUMNS = ("billable_kg", "actual_kg")
FM1_RHS = "ln_kg + ln_km + same_state + C(origin_region) + C(dest_region) + ln_items + C(month)"
KNOT_PREFIX = "ln_km_over_"


@dataclass(frozen=True)
class FreightSpec:
    """Modeling choices for one fit. Defaults follow spec Sec. 10 and CN-52 to CN-58."""
    holdout_start: str = "2018-04-01"
    distance_floor_km: float = 5.0
    distance_knots_km: tuple[float, ...] = (100.0, 300.0, 1000.0)
    min_freight: float = 1.00
    weight_col: str = "billable_kg"


@dataclass(frozen=True)
class Prepared:
    frame: pd.DataFrame       # adds month, model_kg, model_km, ln_kg, ln_km, ln_km_over_<k>,
                              # ln_items, ln_freight
    spec: FreightSpec
    n_input: int
    n_below_min_freight: int


@dataclass(frozen=True)
class B0Fit:
    """Lane lookup: freight per model kg by origin state x destination state, with fallbacks."""
    lane_rate: pd.Series      # index (origin_state, dest_state)
    region_rate: pd.Series    # index (origin_region, dest_region)
    national_rate: float


@dataclass(frozen=True)
class FM1Fit:
    result: object            # statsmodels RegressionResults
    base_month: str           # reference month; shape predictions are at its level
    knots_km: tuple[int, ...]  # distance breaks used in the fit


def prepare(df: pd.DataFrame, spec: FreightSpec = FreightSpec()) -> Prepared:
    """Typed copy with model columns; applies the R$ 1 freight floor and the 5 km floor."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"prepare: missing columns {missing}")
    if spec.weight_col not in WEIGHT_COLUMNS:
        raise ValueError(f"weight_col must be one of {WEIGHT_COLUMNS}, got {spec.weight_col!r}")
    out = df[REQUIRED].copy()
    for col in ["actual_kg", "billable_kg", "distance_km", "freight_paid"]:
        out[col] = out[col].astype(float)
    out["n_items"] = out["n_items"].astype(int)
    out["same_state"] = out["same_state"].astype(bool).astype(int)
    out["purchase_date"] = pd.to_datetime(out["purchase_date"])
    out["month"] = out["purchase_date"].dt.strftime("%Y-%m")
    if (out[spec.weight_col] <= 0).any() or out[spec.weight_col].isna().any():
        raise ValueError(f"{spec.weight_col} must be present and > 0 for every row")
    if (out["n_items"] < 1).any():
        raise ValueError("n_items must be >= 1 for every row")
    low = out["freight_paid"] < spec.min_freight
    out = out.loc[~low].reset_index(drop=True)
    out["model_km"] = out["distance_km"].clip(lower=spec.distance_floor_km)
    out["ln_km"] = np.log(out["model_km"])
    for knot in spec.distance_knots_km:
        out[f"{KNOT_PREFIX}{int(knot)}"] = (out["ln_km"] - np.log(knot)).clip(lower=0.0)
    out["model_kg"] = out[spec.weight_col]
    out["ln_kg"] = np.log(out["model_kg"])
    out["ln_items"] = np.log(out["n_items"])
    out["ln_freight"] = np.log(out["freight_paid"])
    return Prepared(frame=out, spec=spec, n_input=len(df), n_below_min_freight=int(low.sum()))


def time_split(frame: pd.DataFrame, holdout_start: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train = purchases before holdout_start; holdout = on or after. Never shuffled."""
    cut = pd.Timestamp(holdout_start)
    train = frame[frame["purchase_date"] < cut].reset_index(drop=True)
    hold = frame[frame["purchase_date"] >= cut].reset_index(drop=True)
    if train.empty or hold.empty:
        raise ValueError(f"time_split at {holdout_start}: train or holdout is empty")
    return train, hold


def _rate(frame: pd.DataFrame, keys: list[str]) -> pd.Series:
    sums = frame.groupby(keys)[["freight_paid", "model_kg"]].sum()
    return sums["freight_paid"] / sums["model_kg"]


def fit_b0(train: pd.DataFrame) -> B0Fit:
    """Freight per kg as a ratio of sums (total R$ / total kg), not a mean of ratios."""
    return B0Fit(
        lane_rate=_rate(train, ["origin_state", "dest_state"]),
        region_rate=_rate(train, ["origin_region", "dest_region"]),
        national_rate=float(train["freight_paid"].sum() / train["model_kg"].sum()),
    )


def predict_b0(fit: B0Fit, frame: pd.DataFrame) -> pd.Series:
    """Rate x kg. Lanes unseen in training fall back to the region pair, then national."""
    lane = pd.MultiIndex.from_frame(frame[["origin_state", "dest_state"]])
    region = pd.MultiIndex.from_frame(frame[["origin_region", "dest_region"]])
    rate = pd.Series(fit.lane_rate.reindex(lane).to_numpy(), index=frame.index)
    rate = rate.fillna(pd.Series(fit.region_rate.reindex(region).to_numpy(), index=frame.index))
    rate = rate.fillna(fit.national_rate)
    return rate * frame["model_kg"]


def fit_fm1(train: pd.DataFrame) -> FM1Fit:
    """OLS on ln(freight): FM1 shape terms, distance hinges, one effect per purchase month."""
    knots = sorted(int(c[len(KNOT_PREFIX):]) for c in train.columns if c.startswith(KNOT_PREFIX))
    rhs = " + ".join([FM1_RHS] + [f"{KNOT_PREFIX}{k}" for k in knots])
    result = smf.ols(f"ln_freight ~ {rhs}", data=train).fit()
    return FM1Fit(result=result, base_month=str(sorted(train["month"].unique())[0]),
                  knots_km=tuple(knots))


def distance_elasticities(fit: FM1Fit) -> pd.Series:
    """Elasticity of freight to distance in each range (slope of ln freight on ln km)."""
    params = fit.result.params
    slopes, slope = [], float(params["ln_km"])
    edges = [0, *fit.knots_km]
    for i, low in enumerate(edges):
        if i > 0:
            slope += float(params[f"{KNOT_PREFIX}{low}"])
        high = edges[i + 1] if i + 1 < len(edges) else None
        slopes.append((f"{low}-{high} km" if high else f"{low}+ km", slope))
    return pd.Series(dict(slopes), name="distance_elasticity")


def predict_fm1_log(fit: FM1Fit, frame: pd.DataFrame) -> pd.Series:
    """Shape on the log scale: every parcel priced as if bought in the reference month."""
    at_base = frame.assign(month=fit.base_month)
    return pd.Series(np.asarray(fit.result.predict(at_base)), index=frame.index)


def predict_fm1_shape(fit: FM1Fit, frame: pd.DataFrame) -> pd.Series:
    """Shape in R$ (exp of the log shape). Multiply by a level factor to get prices."""
    return np.exp(predict_fm1_log(fit, frame))


def level_factor(actual: pd.Series, shape: pd.Series) -> float:
    """R$ multiplier that makes the shape total equal the actual total for these parcels."""
    total = float(np.sum(shape))
    if total <= 0:
        raise ValueError("level_factor: shape total must be positive")
    return float(np.sum(actual)) / total


def monthly_levels(frame: pd.DataFrame, base_pred: pd.Series) -> pd.Series:
    """Level factor of each purchase month: actual total / base-prediction total."""
    sums = pd.DataFrame({"month": frame["month"], "actual": frame["freight_paid"],
                         "pred": base_pred}).groupby("month")[["actual", "pred"]].sum()
    return sums["actual"] / sums["pred"]


def carry_forward(frame: pd.DataFrame, base_pred: pd.Series, months: list[str]) -> pd.Series:
    """Predict each month in `months` as base_pred x the level of the month before it.

    Uses only information available at the end of the previous month: the honest way to
    test a model whose price level is re-anchored to the latest observed month.
    """
    levels = monthly_levels(frame, base_pred)
    out = pd.Series(np.nan, index=frame.index)
    for m in months:
        prev = (pd.Period(m, "M") - 1).strftime("%Y-%m")
        if prev not in levels.index:
            raise ValueError(f"carry_forward: no parcels in {prev}, the month before {m}")
        rows = frame["month"] == m
        out[rows] = base_pred[rows] * levels[prev]
    return out[frame["month"].isin(months)]


def rolling_forecast(frame: pd.DataFrame, months: list[str], window_months: int | None,
                     model: str = "fm1") -> pd.Series:
    """One month ahead with a refit per target month (CN-59).

    For target month m: fit on the `window_months` months before m (all earlier months if
    None), then predict m as base prediction x the level of month m-1 under that fit.
    Nothing from month m is used.
    """
    if model not in ("fm1", "b0"):
        raise ValueError(f"model must be 'fm1' or 'b0', got {model!r}")
    preds = []
    for m in months:
        target = pd.Period(m, "M")
        prev = (target - 1).strftime("%Y-%m")
        in_train = frame["month"] < m
        if window_months is not None:
            in_train &= frame["month"] >= (target - window_months).strftime("%Y-%m")
        train = frame[in_train]
        last = train["month"] == prev
        if not last.any():
            raise ValueError(f"rolling_forecast: no parcels in {prev}, the month before {m}")
        rows = frame[frame["month"] == m]
        if model == "fm1":
            fit = fit_fm1(train)
            base_train, base_m = predict_fm1_shape(fit, train), predict_fm1_shape(fit, rows)
        else:
            fit = fit_b0(train)
            base_train, base_m = predict_b0(fit, train), predict_b0(fit, rows)
        preds.append(base_m * level_factor(train.loc[last, "freight_paid"], base_train[last]))
    return pd.concat(preds)


def bias_table(frame: pd.DataFrame, pred: pd.Series, key: str,
               limit_pct: float = 10.0, min_share_pct: float = 5.0) -> pd.DataFrame:
    """Gate (c): total error by group; groups with >= min_share_pct of spend are gated."""
    g = pd.DataFrame({key: frame.loc[pred.index, key], "actual": frame.loc[pred.index, "freight_paid"],
                      "pred": pred}).groupby(key, observed=True).agg(
        parcels=("actual", "size"), actual=("actual", "sum"), pred=("pred", "sum"))
    g["share_of_spend_pct"] = 100 * g["actual"] / g["actual"].sum()
    g["total_error_pct"] = 100 * (g["pred"] / g["actual"] - 1)
    g["gated"] = g["share_of_spend_pct"] >= min_share_pct
    g["passes"] = ~g["gated"] | (g["total_error_pct"].abs().round(6) <= limit_pct)
    return g[["parcels", "share_of_spend_pct", "total_error_pct", "gated", "passes"]]


def score(actual: pd.Series, predicted: pd.Series) -> dict[str, float]:
    """Error metrics in R$ per shipment. bias > 0 means the model over-predicts."""
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    if a.shape != p.shape or a.size == 0:
        raise ValueError("score: actual and predicted must be non-empty and the same length")
    err = p - a
    return {
        "n": float(a.size),
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "mape_pct": float(100 * np.mean(np.abs(err) / a)),
        "bias": float(np.mean(err)),
        "total_error_pct": float(100 * (p.sum() - a.sum()) / a.sum()),
    }


def r2_log(actual: pd.Series, predicted_log: pd.Series) -> float:
    """R-squared on the log scale, the scale the regression is fitted on."""
    y = np.log(np.asarray(actual, dtype=float))
    resid = y - np.asarray(predicted_log, dtype=float)
    return float(1 - np.sum(resid ** 2) / np.sum((y - y.mean()) ** 2))
