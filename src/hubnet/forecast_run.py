"""One demand-forecast run (spec Sec. 9; CN-67 to CN-71): evaluate, select, design year, checks.

Pure: takes the rows of mart.demand_monthly_region (analysis window) and the base-year totals,
and returns every row that `hubnet forecast` writes to the model tables, plus the structural
checks. No database access here, so the whole run is testable on simulated demand.

Steps
  1. series: national (ALL = sum of the five regions) and N, NE, CO, SE, S, monthly shipments.
  2. evaluation: rolling origin from Dec 2017, h = 1, 2, 3, every method on matched pairs.
  3. selection: lowest mean MASE if below 1, else naive (forecast.select_method).
  4. design year: every method's path Aug 2018 - Jul 2019; the selected one is central; band,
     growth g and design kg from forecast.design_summary (CN-70).
  5. checks (CN-71): all six series present; each has `n_months` months ending at the last
     analysis month; every series x method has exactly 7 / 6 / 5 pairs; every training window
     ends before its target; every band MAPE in [0, 100). Any failure marks the run FAIL.
     The regional-sum vs national gap is reported in the note, not gated.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from hubnet import forecast as fc

REGIONS = ("N", "NE", "CO", "SE", "S")
SERIES = ("ALL",) + REGIONS


@dataclass(frozen=True)
class ForecastRunSpec:
    first_origin: str = "2017-12"
    n_months: int = 19
    horizons: tuple[int, ...] = fc.HORIZONS
    expected_pairs: tuple[int, ...] = (7, 6, 5)
    design_horizon: int = fc.DESIGN_HORIZON
    band_h: int = fc.BAND_HORIZON


@dataclass(frozen=True)
class ForecastRunResult:
    eval: list[dict]
    metric: list[dict]
    design: list[dict]
    summary: list[dict]
    checks: dict[str, bool]
    note: str

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def _month_date(month: str):
    return pd.Period(month, "M").start_time.date()


def series_from_mart(demand: pd.DataFrame) -> dict[str, pd.Series]:
    """Monthly shipments per region from mart rows (month_start, region_code, shipments); ALL = sum."""
    d = demand.assign(month=pd.to_datetime(demand["month_start"]).dt.strftime("%Y-%m"))
    wide = d.pivot(index="month", columns="region_code", values="shipments").astype(float).sort_index()
    out = {r: wide[r] for r in REGIONS if r in wide.columns}
    if out:
        out = {"ALL": sum(out.values()), **out}
    return out


def base_year_totals(base: pd.DataFrame) -> dict[str, tuple[float, float]]:
    """(shipments, kg) per region from rows (region_code, shipments, kg); ALL = sum of regions."""
    totals = {str(r["region_code"]): (float(r["shipments"]), float(r["kg"])) for _, r in base.iterrows()}
    regional = [totals[r] for r in REGIONS if r in totals]
    totals["ALL"] = (sum(s for s, _ in regional), sum(k for _, k in regional))
    return totals


def run_forecast(demand: pd.DataFrame, base: pd.DataFrame, last_month: str,
                 spec: ForecastRunSpec = ForecastRunSpec()) -> ForecastRunResult:
    """The whole forecast run; returns everything `hubnet forecast` stores."""
    series = series_from_mart(demand)
    base_totals = base_year_totals(base)
    eval_rows, metric_rows, design_rows, summary_rows = [], [], [], []
    window_ok, pairs_ok, leak_ok, band_ok = True, True, True, True
    for name in SERIES:
        if name not in series:
            continue
        y = series[name]
        window_ok &= len(y) == spec.n_months and y.index[-1] == last_month
        ev = fc.rolling_origin(y, spec.first_origin, last_month, spec.horizons)
        metrics = fc.metrics(ev)
        counts = ev.groupby(["method", "h"]).size()
        pairs_ok &= all(counts.get((m, h), 0) == n for m in fc.METHODS
                        for h, n in zip(spec.horizons, spec.expected_pairs))
        leak_ok &= bool((pd.PeriodIndex(ev["train_last"], freq="M") < pd.PeriodIndex(ev["target"], freq="M")).all())
        shipments, kg = base_totals[name]
        summary = fc.design_summary(y, metrics, shipments, kg, spec.design_horizon, spec.band_h)
        chosen = summary["method"]
        band_ok &= 0 <= summary["band_mape_pct"] < 100
        for r in ev.to_dict("records"):
            eval_rows.append({"series": name, "method": r["method"], "origin_month": _month_date(r["origin"]),
                              "target_month": _month_date(r["target"]), "h": r["h"],
                              "train_last_month": _month_date(r["train_last"]), "actual": r["actual"],
                              "forecast": r["forecast"], "error": r["error"], "scale": r["scale"],
                              "alpha": r["alpha"], "beta": r["beta"]})
        for r in metrics.to_dict("records"):
            metric_rows.append({"series": name, **r, "selected": r["method"] == chosen})
        for method in fc.METHODS:
            path, _ = fc.design_path(y, method, spec.design_horizon)
            for r in path.to_dict("records"):
                design_rows.append({"series": name, "method": method, "month": _month_date(r["month"]),
                                    "h": r["h"], "forecast": r["forecast"], "selected": method == chosen})
        summary_rows.append({"series": name, **summary,
                             **{k: _month_date(summary[k]) for k in ("origin_month", "first_month", "last_month")}})
    checks = {"series": set(series) == set(SERIES), "window": bool(window_ok), "pairs": bool(pairs_ok),
              "leakage": bool(leak_ok), "band": bool(band_ok)}
    central = {r["series"]: r["annual_central"] for r in summary_rows}
    if checks["series"]:
        gap = 100 * (sum(central[r] for r in REGIONS) / central["ALL"] - 1)
        coherence = f"regions sum {gap:+.1f}% vs national central"
    else:
        coherence = "regions incomplete"
    failed = [k for k, ok in checks.items() if not ok]
    note = ("all checks pass" if not failed else "failed check(s): " + ", ".join(failed)) + f"; {coherence}"
    return ForecastRunResult(eval=eval_rows, metric=metric_rows, design=design_rows, summary=summary_rows,
                             checks=checks, note=note)
