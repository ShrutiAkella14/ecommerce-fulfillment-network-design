"""Transit-time model (spec Sec. 11, CN-63 to CN-65): baseline T0 and log-linear TM1.

Purpose: for any route option, the probability that the full purchase-to-delivery lead time
is within D days. Lead time = handoff (seller; observed, unchanged by hubs) + carrier transit
(modelled). TM1: ln(max(transit, 0.25)) = mu(ln km, same_state, regions, purchase month)
+ residual; the residual is kept as an empirical distribution (no normality assumption).
Pure functions on rows shaped like mart.shipment_model_frame (include_in_transit_fit).

Approved rules
  * distance floor 5 km, as for freight (CN-52); transit floor 0.25 days (spec Sec. 11).
  * time (CN-63): transit got faster through 2018, so TM1 has one effect per purchase month and
    is refitted on the 3 months before each target month, using no information from the target
    month; the month effects are carried forward with the trend step below (CN-65). Final fit
    on May-Jul 2018 (CN-67).
  * gates (CN-64): (a) TM1 median-days MAE <= 1.05 x T0 MAE (T0 = lane median, which cannot
    price new hub legs); (b) |predicted - observed share of total lead time within D| <= 5
    points at every D; (c) the same by destination region, <= 10 points, for regions with
    >= 5% of parcels.
  * damped trend (CN-65): deliveries got faster every month and the spread shrank, so the
    location for month t = effect(t-1) + phi x (effect(t-1) - effect(t-2)), phi = 1.0 (Holt's
    trend idea), and the residual distribution comes from month t-1 only. phi is chosen by a
    rule fixed in advance: the smallest of 0 / 0.5 / 1 passing all three gates. On May-Aug 2018
    the rule gave 0.5; on the CN-67 holdout (Apr-Jul 2018, Aug 2018 truncated) it gives 1.0.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

REQUIRED = ["purchase_date", "origin_state", "dest_state", "origin_region", "dest_region",
            "same_state", "distance_km", "handoff_days", "transit_days"]
TM1_RHS = "ln_km + same_state + C(origin_region) + C(dest_region) + C(month)"
D_VALUES = (5, 7, 10, 14, 21)
TREND_PHI = 1.0


@dataclass(frozen=True)
class TransitSpec:
    distance_floor_km: float = 5.0
    min_transit_days: float = 0.25


@dataclass(frozen=True)
class T0Fit:
    """Lane lookup: median transit days by origin state x destination state, with fallbacks."""
    lane: pd.Series
    region: pd.Series
    national: float


@dataclass(frozen=True)
class TM1Fit:
    result: object             # statsmodels RegressionResults
    base_month: str            # reference month of the month effects
    resid: np.ndarray          # sorted training residuals: the empirical distribution


def prepare_transit(df: pd.DataFrame, spec: TransitSpec = TransitSpec()) -> pd.DataFrame:
    """Typed copy with month, model_km, ln_km and the log target ln_t."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"prepare_transit: missing columns {missing}")
    out = df[REQUIRED].copy()
    for col in ["distance_km", "handoff_days", "transit_days"]:
        out[col] = out[col].astype(float)
    if out[["handoff_days", "transit_days"]].isna().any().any():
        raise ValueError("handoff_days and transit_days must be present for every row")
    if (out[["handoff_days", "transit_days"]] < 0).any().any():
        raise ValueError("handoff_days and transit_days must be >= 0")
    out["same_state"] = out["same_state"].astype(bool).astype(int)
    out["purchase_date"] = pd.to_datetime(out["purchase_date"])
    out["month"] = out["purchase_date"].dt.strftime("%Y-%m")
    out["model_km"] = out["distance_km"].clip(lower=spec.distance_floor_km)
    out["ln_km"] = np.log(out["model_km"])
    out["ln_t"] = np.log(out["transit_days"].clip(lower=spec.min_transit_days))
    out["total_days"] = out["handoff_days"] + out["transit_days"]
    return out.reset_index(drop=True)


def fit_t0(train: pd.DataFrame) -> T0Fit:
    return T0Fit(lane=train.groupby(["origin_state", "dest_state"])["transit_days"].median(),
                 region=train.groupby(["origin_region", "dest_region"])["transit_days"].median(),
                 national=float(train["transit_days"].median()))


def predict_t0(fit: T0Fit, frame: pd.DataFrame) -> pd.Series:
    """Median transit days of the lane; unseen lanes fall back to the region pair, then national."""
    lane = pd.MultiIndex.from_frame(frame[["origin_state", "dest_state"]])
    region = pd.MultiIndex.from_frame(frame[["origin_region", "dest_region"]])
    out = pd.Series(fit.lane.reindex(lane).to_numpy(), index=frame.index)
    out = out.fillna(pd.Series(fit.region.reindex(region).to_numpy(), index=frame.index))
    return out.fillna(fit.national)


def fit_tm1(train: pd.DataFrame) -> TM1Fit:
    result = smf.ols(f"ln_t ~ {TM1_RHS}", data=train).fit()
    return TM1Fit(result=result, base_month=str(sorted(train["month"].unique())[0]),
                  resid=np.sort(np.asarray(result.resid, dtype=float)))


def shape_log(fit: TM1Fit, frame: pd.DataFrame) -> pd.Series:
    """Log-scale location of each parcel as if bought in the reference month."""
    return pd.Series(np.asarray(fit.result.predict(frame.assign(month=fit.base_month))), index=frame.index)


def month_shift(fit: TM1Fit, month: str) -> float:
    """Month effect on the log scale (0 for the reference month)."""
    if month == fit.base_month:
        return 0.0
    key = f"C(month)[T.{month}]"
    if key not in fit.result.params.index:
        raise ValueError(f"month {month} is not in this fit")
    return float(fit.result.params[key])


def carried_shift(fit: TM1Fit, prev: str, prev2: str, phi: float = TREND_PHI) -> float:
    """Location shift for the next month: effect(prev) + phi x (effect(prev) - effect(prev2))."""
    g1, g2 = month_shift(fit, prev), month_shift(fit, prev2)
    return g1 + phi * (g1 - g2)


def with_month_residuals(fit: TM1Fit, train: pd.DataFrame, month: str) -> TM1Fit:
    """The same fit, with the residual distribution taken from one month of the training rows."""
    sel = (train["month"] == month).to_numpy()
    if not sel.any():
        raise ValueError(f"no training rows in {month}")
    resid = np.sort(np.asarray(fit.result.resid, dtype=float)[sel])
    return TM1Fit(result=fit.result, base_month=fit.base_month, resid=resid)


def ecdf(sorted_values: np.ndarray, x) -> np.ndarray:
    """Share of sorted_values <= x (the empirical distribution function)."""
    return np.searchsorted(sorted_values, np.asarray(x, dtype=float), side="right") / len(sorted_values)


def prob_total_within(fit: TM1Fit, mu: pd.Series, handoff: pd.Series, d: float,
                      min_transit_days: float = 0.25) -> pd.Series:
    """P(handoff + transit <= d) = F(ln(d - handoff) - mu); 0 when the handoff alone exceeds d."""
    room = d - np.asarray(handoff, dtype=float)
    x = np.log(np.clip(room, min_transit_days, None)) - np.asarray(mu, dtype=float)
    return pd.Series(np.where(room > 0, ecdf(fit.resid, x), 0.0), index=mu.index)


def median_days(fit: TM1Fit, mu: pd.Series) -> pd.Series:
    """Median transit days: exp(mu + median residual)."""
    return np.exp(mu + float(np.median(fit.resid)))


def rolling_transit(frame: pd.DataFrame, months: list[str], window_months: int | None,
                    d_values=D_VALUES, phi: float = TREND_PHI) -> pd.DataFrame:
    """One month ahead, refit per target month (CN-63, CN-65). Columns: t0_days, tm1_days, p_<d>.

    For target month m: T0 and TM1 are fitted on the window_months months before m (all
    earlier months if None); TM1's location for m is the damped-trend shift from the effects
    of m-1 and m-2, and its residual distribution is that of month m-1.
    """
    parts = []
    for m in months:
        target = pd.Period(m, "M")
        prev, prev2 = (target - 1).strftime("%Y-%m"), (target - 2).strftime("%Y-%m")
        in_train = frame["month"] < m
        if window_months is not None:
            in_train &= frame["month"] >= (target - window_months).strftime("%Y-%m")
        train = frame[in_train]
        for needed in (prev, prev2):
            if not (train["month"] == needed).any():
                raise ValueError(f"rolling_transit: no parcels in {needed} for target month {m}")
        rows = frame[frame["month"] == m]
        fit = with_month_residuals(fit_tm1(train), train, prev)
        mu = shape_log(fit, rows) + carried_shift(fit, prev, prev2, phi)
        part = pd.DataFrame({"t0_days": predict_t0(fit_t0(train), rows), "tm1_days": median_days(fit, mu)},
                            index=rows.index)
        for d in d_values:
            part[f"p_{d}"] = prob_total_within(fit, mu, rows["handoff_days"], d)
        parts.append(part)
    return pd.concat(parts)


def calibration_table(frame: pd.DataFrame, pred: pd.DataFrame, key: str | None = None,
                      limit_pp: float = 5.0, min_share_pct: float = 0.0,
                      d_values=D_VALUES) -> pd.DataFrame:
    """Predicted vs observed share of total lead time within D, overall or by `key`.

    A row is gated if its group holds >= min_share_pct of the parcels; it passes if
    |predicted - observed| <= limit_pp percentage points (or if it is not gated).
    """
    f = frame.loc[pred.index]
    groups = pd.Series("all", index=f.index) if key is None else f[key].astype(str)
    share = 100 * groups.value_counts(normalize=True)
    rows = []
    for g in sorted(groups.unique()):
        sel = groups == g
        for d in d_values:
            predicted = 100 * float(pred.loc[sel, f"p_{d}"].mean())
            observed = 100 * float((f.loc[sel, "total_days"] <= d).mean())
            gated = bool(share[g] >= min_share_pct)
            diff = predicted - observed
            rows.append({"group_key": key or "all", "group_value": g, "d_days": d,
                         "n_parcels": int(sel.sum()), "share_pct": float(share[g]),
                         "predicted_pct": predicted, "observed_pct": observed, "diff_pp": diff,
                         "gated": gated, "passes": (not gated) or abs(round(diff, 6)) <= limit_pp})
    return pd.DataFrame(rows)
