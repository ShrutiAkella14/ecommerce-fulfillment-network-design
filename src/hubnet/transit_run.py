"""One transit-model run (spec Sec. 11, CN-63 to CN-66): validate, gate, final fit, result rows.

Pure: takes the rows of mart.shipment_model_frame (include_in_transit_fit) and returns every
row that `hubnet fit-transit` writes to the model tables, plus the gate verdicts.

Steps
  1. prepare (5 km floor, 0.25-day floor, total lead time = handoff + transit).
  2. validation: T0 and TM1, 3-month rolling window, trend carry-forward (phi 1.0, CN-67 re-run of the
     CN-65 rule) and previous-month residuals, one month ahead on Apr-Jul 2018.
  3. gates (CN-64): (a) TM1 median-days MAE <= 1.05 x T0 MAE; (b) overall calibration within
     5 points at D = 5, 7, 10, 14, 21; (c) destination regions with >= 5% of parcels within 10.
  4. final fit: TM1 on May-Jul 2018; design-year location = one trend step from Jul 2018
     (Jul effect + phi x (Jul - Jun)); residual distribution = Jul 2018 residuals (CN-65, CN-67).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from hubnet import transit_model as tm


@dataclass(frozen=True)
class TransitRunSpec:
    holdout_months: tuple[str, ...] = ("2018-04", "2018-05", "2018-06", "2018-07")
    window_months: int = 3
    phi: float = tm.TREND_PHI
    gate_a_ratio: float = 1.05
    gate_b_limit_pp: float = 5.0
    gate_c_limit_pp: float = 10.0
    gate_c_min_share_pct: float = 5.0
    transit: tm.TransitSpec = field(default_factory=tm.TransitSpec)

    @property
    def fit_months(self) -> tuple[str, ...]:
        """The final fit window: the last `window_months` months up to the last holdout month."""
        last = pd.Period(self.holdout_months[-1], "M")
        return tuple((last - k).strftime("%Y-%m") for k in range(self.window_months - 1, -1, -1))


@dataclass(frozen=True)
class TransitRunResult:
    fit: dict
    coef: list[dict]
    eval: list[dict]
    calibration: list[dict]
    resid: list[dict]
    range: list[dict]
    gates: dict[str, bool]
    note: str

    @property
    def passed(self) -> bool:
        return all(self.gates.values())


def _month_start(month: str):
    return pd.Period(month, "M").start_time.date()


def _mae_rows(model: str, frame: pd.DataFrame, pred: pd.Series) -> list[dict]:
    actual = frame.loc[pred.index, "transit_days"]
    err = (pred - actual).abs()
    rows = [{"model": model, "group_key": "all", "group_value": "all", "n_parcels": int(len(err)),
             "mae_days": float(err.mean())}]
    for region, e in err.groupby(frame.loc[pred.index, "dest_region"]):
        rows.append({"model": model, "group_key": "dest_region", "group_value": str(region),
                     "n_parcels": int(len(e)), "mae_days": float(e.mean())})
    return rows


def validate(frame: pd.DataFrame, spec: TransitRunSpec) -> tuple[list[dict], list[dict], dict[str, bool]]:
    """One-month-ahead validation; MAE rows, calibration rows and gate verdicts (a, b, c)."""
    pred = tm.rolling_transit(frame, list(spec.holdout_months), spec.window_months, phi=spec.phi)
    eval_rows = _mae_rows("T0", frame, pred["t0_days"]) + _mae_rows("TM1", frame, pred["tm1_days"])
    overall = tm.calibration_table(frame, pred, None, spec.gate_b_limit_pp, 0.0)
    region = tm.calibration_table(frame, pred, "dest_region", spec.gate_c_limit_pp, spec.gate_c_min_share_pct)
    mae = {r["model"]: r["mae_days"] for r in eval_rows if r["group_key"] == "all"}
    gates = {"a": bool(mae["TM1"] <= spec.gate_a_ratio * mae["T0"]),
             "b": bool(overall["passes"].all()), "c": bool(region["passes"].all())}
    calibration = [{k: (v.item() if isinstance(v, np.generic) else v) for k, v in r.items()}
                   for r in pd.concat([overall, region]).to_dict("records")]
    return eval_rows, calibration, gates


def final_fit(frame: pd.DataFrame, spec: TransitRunSpec):
    """TM1 on the final window, the one-step design shift, and the last month's residuals."""
    window = frame[frame["month"].isin(spec.fit_months)]
    if window["month"].nunique() != spec.window_months:
        raise ValueError(f"final fit needs parcels in every month of {spec.fit_months}")
    fit = tm.fit_tm1(window)
    last, before = spec.fit_months[-1], spec.fit_months[-2]
    shift = tm.carried_shift(fit, last, before, spec.phi)
    return fit, tm.with_month_residuals(fit, window, last), shift, window


def run_transit(raw: pd.DataFrame, spec: TransitRunSpec = TransitRunSpec()) -> TransitRunResult:
    """The whole transit run on mart rows; returns everything fit-transit stores."""
    frame = tm.prepare_transit(raw, spec.transit)
    eval_rows, calibration, gates = validate(frame, spec)
    fit, fit_last, shift, window = final_fit(frame, spec)
    res = fit.result
    coef = [{"term": t, "estimate": float(res.params[t]), "std_error": float(res.bse[t]),
             "t_value": float(res.tvalues[t]), "p_value": float(res.pvalues[t])} for t in res.params.index]
    resid = [{"rank": i + 1, "resid": float(r)} for i, r in enumerate(fit_last.resid)]
    ranges = [{"same_state": bool(s), "n_parcels": int(len(g)), "min_km": float(g["model_km"].min()),
               "max_km": float(g["model_km"].max())} for s, g in window.groupby("same_state")]
    failed = [g for g, ok in gates.items() if not ok]
    note = "all gates pass" if not failed else "failed gate(s): " + ", ".join(f"({g})" for g in failed)
    fit_row = {
        "fit_first_month": _month_start(spec.fit_months[0]),
        "fit_last_month": _month_start(spec.fit_months[-1]),
        "window_months": spec.window_months,
        "n_parcels": int(len(window)),
        "distance_floor_km": spec.transit.distance_floor_km,
        "min_transit_days": spec.transit.min_transit_days,
        "base_month": _month_start(fit.base_month),
        "r2_log": float(res.rsquared),
        "trend_phi": spec.phi,
        "design_shift": float(shift),
        "resid_month": _month_start(spec.fit_months[-1]),
        "n_resid": len(resid),
        "holdout_first_month": _month_start(spec.holdout_months[0]),
        "holdout_last_month": _month_start(spec.holdout_months[-1]),
        "gate_a_pass": gates["a"], "gate_b_pass": gates["b"], "gate_c_pass": gates["c"],
    }
    return TransitRunResult(fit=fit_row, coef=coef, eval=eval_rows, calibration=calibration,
                            resid=resid, range=ranges, gates=gates, note=note)
