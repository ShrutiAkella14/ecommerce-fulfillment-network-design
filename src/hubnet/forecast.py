"""Demand forecast methods (spec Sec. 9; CN-67/68 window): naive, MA(3), SES and Holt.

Written from the recursions taught in the course, so every number can be traced by hand.
statsmodels is used only in a test, as an independent cross-check of SES and Holt.

Conventions (fixed before any result):
  * a series y_1..y_n is one monthly shipment count per month, oldest first.
  * naive: F(t+h) = y_t.   MA(3): F(t+h) = mean(y_t, y_t-1, y_t-2).   Both are flat in h.
  * SES: L_1 = y_1; L_t = a*y_t + (1-a)*L_t-1; F(t+h) = L_t (flat).
  * Holt: L_1 = y_1, T_1 = mean of the first 3 differences (needs 4 points);
          L_t = a*y_t + (1-a)*(L_t-1 + T_t-1); T_t = b*(L_t - L_t-1) + (1-b)*T_t-1;
          F(t+h) = L_t + h*T_t.
  * a (SES), a and b (Holt) minimise the one-step SSE over t = 2..n of the series they are
    given, on the grid 0.05, 0.10, ..., 0.95; ties go to the smaller value (a first, then b).
  * `forecast` fits on exactly the series it receives, so a caller that passes only the
    training months cannot leak later data into the parameters.
  * evaluation (piece 2): rolling origin; every method refitted at every origin on the months
    up to the origin; within a horizon all methods share the same (origin, target) pairs.
    MASE scales each absolute error by the in-sample naive MAE of that origin's training
    months (Hyndman & Koehler 2006). Central method = lowest mean MASE across horizons if
    below 1, otherwise naive.
  * design year (piece 3, CN-68/70): the selected method refitted on the whole window forecasts
    h = 1..12; band = central x (1 -/+ its own out-of-sample h = 3 MAPE); g = annual / base-year
    shipments; design kg = shipments x base-year kg per shipment.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

METHODS = ("naive", "ma3", "ses", "holt")
GRID = tuple(round(0.05 * k, 2) for k in range(1, 20))


def _series(y, min_len: int = 1) -> np.ndarray:
    arr = np.asarray(y, dtype=float)
    if arr.ndim != 1 or len(arr) < min_len:
        raise ValueError(f"need a 1-D series with at least {min_len} points, got shape {arr.shape}")
    if not np.isfinite(arr).all():
        raise ValueError("series contains NaN or infinite values")
    return arr


def _horizon(h: int) -> int:
    if int(h) != h or h < 1:
        raise ValueError(f"horizon must be a positive integer, got {h!r}")
    return int(h)


def naive(y, h: int) -> np.ndarray:
    arr = _series(y)
    return np.full(_horizon(h), arr[-1])


def moving_average(y, h: int, n: int = 3) -> np.ndarray:
    arr = _series(y, n)
    return np.full(_horizon(h), arr[-n:].mean())


def ses_path(y, alpha: float) -> tuple[np.ndarray, np.ndarray]:
    """Levels L_1..L_n and one-step forecasts (first entry NaN: nothing forecasts y_1)."""
    arr = _series(y)
    level = np.empty(len(arr))
    one_step = np.full(len(arr), np.nan)
    level[0] = arr[0]
    for t in range(1, len(arr)):
        one_step[t] = level[t - 1]
        level[t] = alpha * arr[t] + (1 - alpha) * level[t - 1]
    return level, one_step


def holt_path(y, alpha: float, beta: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Levels, trends and one-step forecasts (first entry NaN)."""
    arr = _series(y, 4)
    level, trend = np.empty(len(arr)), np.empty(len(arr))
    one_step = np.full(len(arr), np.nan)
    level[0], trend[0] = arr[0], np.diff(arr[:4]).mean()
    for t in range(1, len(arr)):
        one_step[t] = level[t - 1] + trend[t - 1]
        level[t] = alpha * arr[t] + (1 - alpha) * one_step[t]
        trend[t] = beta * (level[t] - level[t - 1]) + (1 - beta) * trend[t - 1]
    return level, trend, one_step


def one_step_sse(y, one_step) -> float:
    arr = _series(y)
    return float(((arr[1:] - np.asarray(one_step, dtype=float)[1:]) ** 2).sum())


def fit_ses(y) -> float:
    arr = _series(y, 2)
    sse = [one_step_sse(arr, ses_path(arr, a)[1]) for a in GRID]
    return GRID[int(np.argmin(sse))]


def fit_holt(y) -> tuple[float, float]:
    arr = _series(y, 4)
    pairs = [(a, b) for a in GRID for b in GRID]
    sse = [one_step_sse(arr, holt_path(arr, a, b)[2]) for a, b in pairs]
    return pairs[int(np.argmin(sse))]


def ses(y, h: int, alpha: float) -> np.ndarray:
    return np.full(_horizon(h), ses_path(y, alpha)[0][-1])


def holt(y, h: int, alpha: float, beta: float) -> np.ndarray:
    level, trend, _ = holt_path(y, alpha, beta)
    return level[-1] + trend[-1] * np.arange(1, _horizon(h) + 1)


def forecast(method: str, y, h: int) -> tuple[np.ndarray, dict]:
    """Fit `method` on y (and only y) and forecast h steps ahead; returns (forecasts, params)."""
    if method == "naive":
        return naive(y, h), {}
    if method == "ma3":
        return moving_average(y, h, 3), {}
    if method == "ses":
        alpha = fit_ses(y)
        return ses(y, h, alpha), {"alpha": alpha}
    if method == "holt":
        alpha, beta = fit_holt(y)
        return holt(y, h, alpha, beta), {"alpha": alpha, "beta": beta}
    raise ValueError(f"unknown method {method!r}; expected one of {METHODS}")


# --- Piece 2: rolling-origin evaluation, metrics and the selection rule (spec Sec. 9) --------

HORIZONS = (1, 2, 3)


def _monthly(y) -> pd.Series:
    if not isinstance(y, pd.Series):
        raise ValueError("rolling_origin needs a pandas Series indexed by month 'YYYY-MM'")
    idx = pd.PeriodIndex(y.index.astype(str), freq="M")
    steps = [b.ordinal - a.ordinal for a, b in zip(idx[:-1], idx[1:])]
    if len(idx) == 0 or any(step != 1 for step in steps):
        raise ValueError("months must be consecutive and in order (the mart is zero-filled)")
    return pd.Series(_series(y.to_numpy()), index=idx)


def naive_scale(train) -> float:
    """In-sample one-step naive MAE of a training series: the MASE denominator."""
    arr = _series(train, 2)
    scale = float(np.abs(np.diff(arr)).mean())
    if scale == 0:
        raise ValueError("training series is constant: MASE is undefined")
    return scale


def rolling_origin(y: pd.Series, first_origin: str, last_target: str, horizons=HORIZONS,
                   methods=METHODS) -> pd.DataFrame:
    """One row per (method, origin, horizon) whose target month is <= last_target.

    At each origin every method is refitted on the months up to and including the origin only,
    and every method forecasts every horizon, so within a horizon all methods are scored on
    the identical (origin, target) pairs. error = forecast - actual (course convention).
    """
    s = _monthly(y)
    first, last = pd.Period(first_origin, "M"), pd.Period(last_target, "M")
    if first not in s.index or last not in s.index or first >= last:
        raise ValueError(f"origin {first_origin} and last target {last_target} must lie in the series, in order")
    rows = []
    for origin in s.index[(s.index >= first) & (s.index < last)]:
        train = s[s.index <= origin]
        steps = [h for h in horizons if origin + h <= last]
        scale = naive_scale(train.to_numpy())
        for method in methods:
            pred, params = forecast(method, train.to_numpy(), max(steps))
            for h in steps:
                actual, value = float(s[origin + h]), float(pred[h - 1])
                rows.append({"method": method, "origin": str(origin), "target": str(origin + h), "h": h,
                             "train_last": str(train.index.max()), "actual": actual, "forecast": value,
                             "error": value - actual, "scale": scale,
                             "alpha": params.get("alpha"), "beta": params.get("beta")})
    return pd.DataFrame(rows)


def metrics(evaluation: pd.DataFrame) -> pd.DataFrame:
    """Per method and horizon: pairs, MAE, RMSE, MAPE (%), bias (mean of F - D) and MASE."""
    e = evaluation.assign(
        abs_err=evaluation["error"].abs(),
        sq_err=evaluation["error"] ** 2,
        ape_pct=100 * evaluation["error"].abs() / evaluation["actual"].where(evaluation["actual"] != 0),
        scaled=evaluation["error"].abs() / evaluation["scale"])
    out = e.groupby(["method", "h"], sort=False).agg(
        n_pairs=("error", "size"), mae=("abs_err", "mean"), mse=("sq_err", "mean"),
        mape_pct=("ape_pct", "mean"), bias=("error", "mean"), mase=("scaled", "mean")).reset_index()
    out["rmse"] = np.sqrt(out.pop("mse"))
    return out[["method", "h", "n_pairs", "mae", "rmse", "mape_pct", "bias", "mase"]]


def select_method(metric_table: pd.DataFrame) -> tuple[str, dict]:
    """Central method = lowest mean MASE across horizons if that is below 1, else naive.

    Ties go to the earlier method in METHODS. Returns (method, mean MASE by method).
    """
    mean_mase = {m: float(v) for m, v in metric_table.groupby("method")["mase"].mean().items()}
    best = min((m for m in METHODS if m in mean_mase), key=lambda m: (mean_mase[m], METHODS.index(m)))
    return (best if mean_mase[best] < 1 else "naive"), mean_mase


# --- Piece 3: design-year forecast, error-based band, growth and design kg (CN-68, CN-70) ----

DESIGN_HORIZON = 12
BAND_HORIZON = 3


def design_path(y: pd.Series, method: str, horizon: int = DESIGN_HORIZON) -> tuple[pd.DataFrame, dict]:
    """Refit `method` on the whole series and forecast the next `horizon` months."""
    s = _monthly(y)
    pred, params = forecast(method, s.to_numpy(), horizon)
    months = [str(s.index[-1] + k) for k in range(1, _horizon(horizon) + 1)]
    return pd.DataFrame({"method": method, "month": months, "h": range(1, horizon + 1),
                         "forecast": pred}), params


def error_band(central: float, mape_pct: float) -> tuple[float, float]:
    """Low and high = central x (1 -/+ MAPE) (CN-70)."""
    if not 0 <= mape_pct < 100:
        raise ValueError(f"band MAPE must be in [0, 100), got {mape_pct}")
    return central * (1 - mape_pct / 100), central * (1 + mape_pct / 100)


def design_summary(y: pd.Series, metric_table: pd.DataFrame, base_year_shipments: float,
                   base_year_kg: float, horizon: int = DESIGN_HORIZON,
                   band_h: int = BAND_HORIZON) -> dict:
    """Selected method, its design-year annual total with the CN-70 band, growth and design kg."""
    if base_year_shipments <= 0 or base_year_kg <= 0:
        raise ValueError("base-year shipments and kg must be positive")
    method, mean_mase = select_method(metric_table)
    row = metric_table[(metric_table["method"] == method) & (metric_table["h"] == band_h)]
    if len(row) != 1:
        raise ValueError(f"no single h={band_h} metric row for {method}")
    mape = float(row["mape_pct"].iloc[0])
    path, params = design_path(y, method, horizon)
    central = float(path["forecast"].sum())
    low, high = error_band(central, mape)
    kg_per = base_year_kg / base_year_shipments
    return {"method": method, "mean_mase": mean_mase[method], "band_mape_pct": mape,
            "alpha": params.get("alpha"), "beta": params.get("beta"),
            "origin_month": str(_monthly(y).index[-1]), "first_month": path["month"].iloc[0],
            "last_month": path["month"].iloc[-1],
            "annual_low": low, "annual_central": central, "annual_high": high,
            "base_year_shipments": float(base_year_shipments),
            "g_low": low / base_year_shipments, "g_central": central / base_year_shipments,
            "g_high": high / base_year_shipments,
            "base_year_kg": float(base_year_kg), "kg_per_shipment": kg_per,
            "design_kg_low": low * kg_per, "design_kg_central": central * kg_per,
            "design_kg_high": high * kg_per}
