"""Unit tests for hubnet.plots with small hand-built tables (no database)."""
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from hubnet import plots  # noqa: E402


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _draw(fn, df):
    """Call a plot function, check the shared contract, return the figure."""
    before = df.copy(deep=True)
    fig = fn(df)
    pd.testing.assert_frame_equal(df, before)
    assert isinstance(fig, Figure)
    assert fig.axes[0].get_title().startswith("[Observed]")
    return fig


def test_demand_trend_sums_states_per_month_and_shows_kg_per_shipment():
    demand = pd.DataFrame({
        "month_start": ["2017-02-01", "2017-01-01", "2017-01-01", "2017-02-01"],
        "shipments": [20, 10, 5, 10],
        "kg": [30.0, 20.0, 10.0, 15.0],
    })
    fig = _draw(plots.fig_demand_trend, demand)
    assert [p.get_height() for p in fig.axes[0].patches] == [15, 30]
    assert list(fig.axes[1].lines[0].get_ydata()) == pytest.approx([2.0, 1.5])


def test_lane_pareto_reaches_100_and_marks_the_80_percent_point():
    lanes = pd.DataFrame({"freight_paid": [20.0, 50.0, 30.0]})
    fig = _draw(plots.fig_lane_pareto, lanes)
    assert list(fig.axes[0].lines[0].get_ydata()) == pytest.approx([50.0, 80.0, 100.0])
    assert "2 of 3 lanes" in fig.axes[0].texts[0].get_text()


def test_freight_grid_is_ordered_and_leaves_missing_cells_blank():
    bands = pd.DataFrame({
        "distance_band_order": [2, 1, 1],
        "distance_band": ["far", "near", "near"],
        "weight_band_order": [1, 2, 1],
        "weight_band": ["light", "heavy", "light"],
        "freight_per_billable_kg": [40.0, 5.0, 20.0],
    })
    fig = _draw(plots.fig_freight_grid, bands)
    values = fig.axes[0].images[0].get_array()
    assert values.shape == (2, 2)
    assert values[0, 0] == 20.0 and values[0, 1] == 5.0 and values[1, 0] == 40.0
    assert np.ma.is_masked(values[1, 1]) or np.isnan(values[1, 1])
    assert len(fig.axes[0].texts) == 3


def test_late_cause_sums_across_rows_and_labels_shares():
    dispatch = pd.DataFrame({
        "late_after_late_dispatch": [3, 1],
        "late_after_on_time_dispatch": [6, 2],
    })
    fig = _draw(plots.fig_late_cause, dispatch)
    assert [p.get_width() for p in fig.axes[0].patches] == [4, 8]
    assert "66.7%" in fig.axes[0].texts[1].get_text()


def test_review_by_lateness_orders_bands():
    reviews = pd.DataFrame({
        "band_order": [2, 1],
        "lateness_band": ["late", "early"],
        "mean_score": [2.0, 4.5],
        "pct_1_2_star": [60.0, 8.0],
    })
    fig = _draw(plots.fig_review_by_lateness, reviews)
    assert [t.get_text() for t in fig.axes[0].get_xticklabels()] == ["early", "late"]
    assert [p.get_height() for p in fig.axes[0].patches] == [4.5, 2.0]


def test_wrong_input_raises_a_clear_error():
    with pytest.raises(ValueError, match="missing columns"):
        plots.fig_lane_pareto(pd.DataFrame({"x": [1]}))
