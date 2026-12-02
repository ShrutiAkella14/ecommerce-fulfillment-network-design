"""One freight-model run (spec Sec. 10, CN-52 to CN-61): validate, gate, final fit, result rows.

Pure: takes the rows of mart.shipment_model_frame (include_in_freight_fit) and returns every
row that `hubnet fit-freight` writes to the model tables, plus the gate verdicts. No database
access here, so the whole run is testable on simulated parcels.

Steps
  1. prepare (CN-52/53/54, actual kg) the whole frame.
  2. validation: B0 and FM1, 3-month rolling window, one month ahead on Apr-Jul 2018 (CN-59, CN-67).
  3. gates: (a) FM1 MAE < B0 MAE; (b) |FM1 total error| <= 5%; (c) no gated region or distance
     band beyond +-10% (CN-57).
  4. final fit: FM1 on the last `window_months` months (May-Jul 2018); design-year level =
     actual / shape total over the same months (CN-56); distance range by same_state.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from hubnet import freight_model as fm

KM_BAND_EDGES = (0, 100, 300, 600, 1000, 2000, 1_000_000)
KM_BAND_LABELS = ("0-100", "100-300", "300-600", "600-1000", "1000-2000", "2000+")
GROUP_KEYS = ("dest_region", "origin_region", "km_band")


@dataclass(frozen=True)
class FreightRunSpec:
    holdout_months: tuple[str, ...] = ("2018-04", "2018-05", "2018-06", "2018-07")
    window_months: int = 3
    gate_b_limit_pct: float = 5.0
    gate_c_limit_pct: float = 10.0
    gate_c_min_share_pct: float = 5.0
    freight: fm.FreightSpec = field(default_factory=lambda: fm.FreightSpec(weight_col="actual_kg"))

    @property
    def fit_months(self) -> tuple[str, ...]:
        """The final fit window: the last `window_months` months up to the last holdout month."""
        last = pd.Period(self.holdout_months[-1], "M")
        return tuple((last - k).strftime("%Y-%m") for k in range(self.window_months - 1, -1, -1))


@dataclass(frozen=True)
class FreightRunResult:
    fit: dict
    coef: list[dict]
    eval: list[dict]
    range: list[dict]
    gates: dict[str, bool]
    note: str

    @property
    def passed(self) -> bool:
        return all(self.gates.values())


def _month_start(month: str):
    return pd.Period(month, "M").start_time.date()


def _with_bands(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.assign(km_band=pd.cut(frame["model_km"], list(KM_BAND_EDGES),
                                       labels=list(KM_BAND_LABELS)).astype(str))


def _eval_row(model: str, key: str, value: str, n: int, share: float, actual, pred,
              gated: bool, passes: bool) -> dict:
    a, p = np.asarray(actual, dtype=float), np.asarray(pred, dtype=float)
    return {"model": model, "group_key": key, "group_value": value, "n_parcels": int(n),
            "share_of_spend_pct": float(share), "mae": float(np.mean(np.abs(p - a))),
            "total_error_pct": float(100 * (p.sum() - a.sum()) / a.sum()),
            "gated": bool(gated), "passes": bool(passes)}


def validate(frame: pd.DataFrame, spec: FreightRunSpec) -> tuple[list[dict], dict[str, bool]]:
    """One-month-ahead validation of B0 and FM1; eval rows and gate verdicts (a, b, c)."""
    months = list(spec.holdout_months)
    b0 = fm.rolling_forecast(frame, months, spec.window_months, "b0")
    fm1 = fm.rolling_forecast(frame, months, spec.window_months, "fm1")
    actual = frame.loc[fm1.index, "freight_paid"]
    s_b0, s_fm1 = fm.score(actual, b0.loc[fm1.index]), fm.score(actual, fm1)
    gate_a = s_fm1["mae"] < s_b0["mae"]
    gate_b = abs(s_fm1["total_error_pct"]) <= spec.gate_b_limit_pct
    rows = [_eval_row("B0", "all", "all", len(actual), 100.0, actual, b0.loc[fm1.index], False, True),
            _eval_row("FM1", "all", "all", len(actual), 100.0, actual, fm1, True, gate_b)]
    gate_c = True
    for key in GROUP_KEYS:
        table = fm.bias_table(frame, fm1, key, spec.gate_c_limit_pct, spec.gate_c_min_share_pct)
        groups = frame.loc[fm1.index, key]
        for value, r in table.iterrows():
            sel = groups == value
            rows.append(_eval_row("FM1", key, str(value), r["parcels"], r["share_of_spend_pct"],
                                  actual[sel], fm1[sel], r["gated"], r["passes"]))
        gate_c = gate_c and bool(table["passes"].all())
    return rows, {"a": bool(gate_a), "b": bool(gate_b), "c": gate_c}


def final_fit(frame: pd.DataFrame, spec: FreightRunSpec) -> tuple[fm.FM1Fit, float, pd.DataFrame]:
    """FM1 on the final window and the design-year level factor over the same months."""
    window = frame[frame["month"].isin(spec.fit_months)]
    if window["month"].nunique() != spec.window_months:
        raise ValueError(f"final fit needs parcels in every month of {spec.fit_months}")
    fit = fm.fit_fm1(window)
    level = fm.level_factor(window["freight_paid"], fm.predict_fm1_shape(fit, window))
    return fit, level, window


def run_freight(raw: pd.DataFrame, spec: FreightRunSpec = FreightRunSpec()) -> FreightRunResult:
    """The whole freight run on mart rows; returns everything fit-freight stores."""
    prepared = fm.prepare(raw, spec.freight)
    frame = _with_bands(prepared.frame)
    eval_rows, gates = validate(frame, spec)
    fit, level, window = final_fit(frame, spec)
    res = fit.result
    coef = [{"term": t, "estimate": float(res.params[t]), "std_error": float(res.bse[t]),
             "t_value": float(res.tvalues[t]), "p_value": float(res.pvalues[t])} for t in res.params.index]
    ranges = [{"same_state": bool(s), "n_parcels": int(len(g)), "min_km": float(g["model_km"].min()),
               "max_km": float(g["model_km"].max())} for s, g in window.groupby("same_state")]
    failed = [g for g, ok in gates.items() if not ok]
    note = "all gates pass" if not failed else "failed gate(s): " + ", ".join(f"({g})" for g in failed)
    fit_row = {
        "fit_first_month": _month_start(spec.fit_months[0]),
        "fit_last_month": _month_start(spec.fit_months[-1]),
        "window_months": spec.window_months,
        "n_parcels": int(len(window)),
        "n_below_min_freight": prepared.n_below_min_freight,
        "weight_col": spec.freight.weight_col,
        "min_freight": spec.freight.min_freight,
        "distance_floor_km": spec.freight.distance_floor_km,
        "distance_knots_km": [int(k) for k in spec.freight.distance_knots_km],
        "base_month": _month_start(fit.base_month),
        "r2_log": float(res.rsquared),
        "design_level_factor": float(level),
        "level_first_month": _month_start(spec.fit_months[0]),
        "level_last_month": _month_start(spec.fit_months[-1]),
        "holdout_first_month": _month_start(spec.holdout_months[0]),
        "holdout_last_month": _month_start(spec.holdout_months[-1]),
        "gate_a_pass": gates["a"], "gate_b_pass": gates["b"], "gate_c_pass": gates["c"],
    }
    return FreightRunResult(fit=fit_row, coef=coef, eval=eval_rows, range=ranges, gates=gates, note=note)
