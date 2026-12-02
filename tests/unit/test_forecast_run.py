"""hubnet.forecast_run on simulated demand: the rows `hubnet forecast` would store, and the checks."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from hubnet import forecast_run as fr

MONTHS = pd.period_range("2017-01", "2018-07", freq="M")
LEVEL = {"N": 100, "NE": 600, "CO": 400, "SE": 4500, "S": 900}


def _demand(months=MONTHS, regions=fr.REGIONS, seed=7):
    rng = np.random.default_rng(seed)
    rows = []
    for r in regions:
        for i, m in enumerate(months):
            ramp = min(1.0, 0.3 + 0.07 * i)                          # 2017 ramp, then flat
            rows.append({"month_start": m.start_time.date(), "region_code": r,
                         "shipments": int(LEVEL[r] * ramp * (1 + rng.normal(0, 0.05)))})
    return pd.DataFrame(rows)


def _base(regions=fr.REGIONS):
    return pd.DataFrame([{"region_code": r, "shipments": 12 * LEVEL[r], "kg": 12 * LEVEL[r] * 2.3}
                         for r in regions])


@pytest.fixture(scope="module")
def result():
    return fr.run_forecast(_demand(), _base(), "2018-07")


def test_row_counts_checks_and_note(result):
    assert (len(result.eval), len(result.metric), len(result.design), len(result.summary)) == (432, 72, 288, 6)
    assert result.checks == {"series": True, "window": True, "pairs": True, "leakage": True, "band": True}
    assert result.passed and result.note.startswith("all checks pass; regions sum ")


def test_one_selected_method_per_series_everywhere(result):
    summary = {r["series"]: r["method"] for r in result.summary}
    assert set(summary) == set(fr.SERIES)
    for name, method in summary.items():
        assert {r["method"] for r in result.metric if r["series"] == name and r["selected"]} == {method}
        assert sum(r["selected"] for r in result.design if r["series"] == name) == 12


def test_dates_and_design_months(result):
    assert all(isinstance(r["origin_month"], dt.date) and r["train_last_month"] < r["target_month"]
               for r in result.eval)
    months = sorted({r["month"] for r in result.design})
    assert months[0] == dt.date(2018, 8, 1) and months[-1] == dt.date(2019, 7, 1) and len(months) == 12
    s = result.summary[0]
    assert (s["origin_month"], s["first_month"], s["last_month"]) == \
           (dt.date(2018, 7, 1), dt.date(2018, 8, 1), dt.date(2019, 7, 1))


def test_national_is_the_sum_of_regions():
    series = fr.series_from_mart(_demand())
    assert series["ALL"].tolist() == pytest.approx(sum(series[r] for r in fr.REGIONS).tolist())
    totals = fr.base_year_totals(_base())
    assert totals["ALL"] == pytest.approx((12 * sum(LEVEL.values()), 12 * sum(LEVEL.values()) * 2.3))


def test_missing_region_or_wrong_window_fails_but_still_returns_rows():
    res = fr.run_forecast(_demand(regions=("N", "NE", "CO", "SE")), _base(), "2018-07")
    assert res.checks["series"] is False and not res.passed
    assert res.note.startswith("failed check(s): series") and len(res.summary) == 5
    res = fr.run_forecast(_demand(months=pd.period_range("2017-02", "2018-07", freq="M")), _base(), "2018-07")
    assert res.checks["window"] is False and res.note.startswith("failed check(s): window")
