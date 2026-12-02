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
"""
from __future__ import annotations

import numpy as np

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
