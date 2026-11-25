"""Freight-cost model (spec Sec. 10): baseline B0 and log-log regression FM1.

Purpose: price any parcel leg (today's direct legs and a hub's final leg) on one scale
learned from the freight customers actually paid. Everything here is pure: it takes a
DataFrame shaped like mart.shipment_model_frame and returns new objects, so it can be
tested without a database. Loading, gates and writing results come in later pieces.

Approved rules (change notes CN-52 to CN-55):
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


@dataclass(frozen=True)
class FreightSpec:
    """Modeling choices for one fit. Defaults follow spec Sec. 10 and CN-52 to CN-55."""
    holdout_start: str = "2018-05-01"
    distance_floor_km: float = 5.0
    min_freight: float = 1.00
    weight_col: str = "billable_kg"


@dataclass(frozen=True)
class Prepared:
    frame: pd.DataFrame       # adds month, model_kg, model_km, ln_kg, ln_km, ln_items, ln_freight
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
    """OLS on ln(freight): FM1 shape terms plus one effect per purchase month."""
    result = smf.ols(f"ln_freight ~ {FM1_RHS}", data=train).fit()
    return FM1Fit(result=result, base_month=str(sorted(train["month"].unique())[0]))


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
