"""Figures for notebooks and the README. Power BI is the main visual layer.

Every function takes a DataFrame read from a bi view, never modifies it, and returns
a matplotlib Figure. Titles carry a class tag (spec Sec. 17): these charts show
observed data, so they say [Observed]. Model charts added in Phase 8 will say
[Modeled] or [Scenario] and never plot a non-Optimal result.
"""
from __future__ import annotations

from collections.abc import Sequence

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

TAG_OBSERVED = "[Observed]"
_BLUE, _RED, _GREY, _ORANGE = "#4C78A8", "#E45756", "#9D9D9D", "#F58518"


def _require(df: pd.DataFrame, columns: Sequence[str], name: str) -> None:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"{name}: missing columns {missing}")


def fig_demand_trend(demand: pd.DataFrame) -> Figure:
    """National shipments per month (bars) and kg per shipment (line). Input: bi.v_demand_monthly."""
    _require(demand, ["month_start", "shipments", "kg"], "fig_demand_trend")
    nat = (
        demand.assign(kg=demand["kg"].astype(float))
        .groupby("month_start", as_index=False)[["shipments", "kg"]]
        .sum()
        .sort_values("month_start")
    )
    kg_per_shipment = nat["kg"] / nat["shipments"].where(nat["shipments"] > 0)
    x = pd.to_datetime(nat["month_start"])
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.bar(x, nat["shipments"], width=20, color=_BLUE, label="Shipments")
    ax.set_ylabel("Shipments per month")
    ax2 = ax.twinx()
    ax2.plot(x, kg_per_shipment, color=_RED, marker="o", label="kg per shipment")
    ax2.set_ylabel("Average kg per shipment")
    ax2.set_ylim(bottom=0)
    lines = ax.get_legend_handles_labels()
    lines2 = ax2.get_legend_handles_labels()
    ax.legend(lines[0] + lines2[0], lines[1] + lines2[1], loc="upper left")
    ax.set_title(f"{TAG_OBSERVED} Demand by purchase month and average parcel weight")
    fig.tight_layout()
    return fig


def fig_lane_pareto(lanes: pd.DataFrame) -> Figure:
    """Cumulative share of freight spend by lanes ranked by spend. Input: bi.v_lane_performance."""
    _require(lanes, ["freight_paid"], "fig_lane_pareto")
    spend = lanes["freight_paid"].astype(float).sort_values(ascending=False).to_numpy()
    cum = 100 * np.cumsum(spend) / spend.sum()
    rank = np.arange(1, len(spend) + 1)
    n80 = int(np.argmax(cum >= 80)) + 1
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(rank, cum, color=_BLUE)
    ax.axhline(80, linestyle="--", color=_GREY)
    ax.axvline(n80, linestyle=":", color=_GREY)
    ax.annotate(
        f"{n80} of {len(spend)} lanes = 80% of spend",
        xy=(n80, 80),
        xytext=(n80 + max(1, len(spend) // 10), 55),
        arrowprops={"arrowstyle": "->", "color": _GREY},
    )
    ax.set_xlabel("Lanes ranked by freight spend")
    ax.set_ylabel("Cumulative share of freight spend (%)")
    ax.set_ylim(0, 101)
    ax.set_title(f"{TAG_OBSERVED} Freight spend is concentrated in few lanes (base year)")
    fig.tight_layout()
    return fig


def fig_freight_grid(bands: pd.DataFrame) -> Figure:
    """Heatmap of freight per billable kg, distance band x weight band. Input: bi.v_freight_band."""
    cols = ["distance_band_order", "distance_band", "weight_band_order", "weight_band",
            "freight_per_billable_kg"]
    _require(bands, cols, "fig_freight_grid")
    grid = (
        bands.pivot(index=["distance_band_order", "distance_band"],
                    columns=["weight_band_order", "weight_band"],
                    values="freight_per_billable_kg")
        .sort_index(axis=0)
        .sort_index(axis=1)
    )
    values = grid.astype(float).to_numpy()
    fig, ax = plt.subplots(figsize=(9, 5))
    image = ax.imshow(values, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(values.shape[1]), [c[1] for c in grid.columns])
    ax.set_yticks(range(values.shape[0]), [r[1] for r in grid.index])
    dark = np.nanmax(values) * 0.6
    for i in range(values.shape[0]):
        for j in range(values.shape[1]):
            if not np.isnan(values[i, j]):
                ax.text(j, i, f"{values[i, j]:.1f}", ha="center", va="center", fontsize=8,
                        color="white" if values[i, j] > dark else "black")
    fig.colorbar(image, ax=ax, label=r"R\$ per billable kg")
    ax.set_xlabel("Billable weight band")
    ax.set_ylabel("Distance band (great-circle)")
    ax.set_title(f"{TAG_OBSERVED} Freight per billable kg by distance and parcel weight (base year)")
    fig.tight_layout()
    return fig


def fig_late_cause(dispatch: pd.DataFrame) -> Figure:
    """Late shipments split by seller-late vs carrier-late. Input: bi.v_dispatch_compliance."""
    _require(dispatch, ["late_after_late_dispatch", "late_after_on_time_dispatch"], "fig_late_cause")
    seller = int(dispatch["late_after_late_dispatch"].sum())
    carrier = int(dispatch["late_after_on_time_dispatch"].sum())
    total = seller + carrier
    labels = ["Seller dispatched late", "Seller on time, carrier late"]
    fig, ax = plt.subplots(figsize=(8, 3.5))
    bars = ax.barh(labels, [seller, carrier], color=[_ORANGE, _BLUE])
    for bar, value in zip(bars, [seller, carrier]):
        share = f" ({100 * value / total:.1f}%)" if total else ""
        ax.text(value, bar.get_y() + bar.get_height() / 2, f" {value:,}{share}", va="center")
    ax.set_xlim(0, max(seller, carrier, 1) * 1.35)
    ax.set_xlabel("Late shipments (single seller, analysis window)")
    ax.set_title(f"{TAG_OBSERVED} Where late parcels lose time")
    fig.tight_layout()
    return fig


def fig_review_by_lateness(reviews: pd.DataFrame) -> Figure:
    """Mean review score (bars) and 1-2 star share (line) by lateness band. Input: bi.v_late_vs_review."""
    _require(reviews, ["band_order", "lateness_band", "mean_score", "pct_1_2_star"],
             "fig_review_by_lateness")
    r = reviews.sort_values("band_order")
    x = np.arange(len(r))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.bar(x, r["mean_score"].astype(float), color=_BLUE, label="Mean score")
    ax.set_ylim(0, 5)
    ax.set_ylabel("Mean review score (1-5)")
    ax.set_xticks(x, r["lateness_band"], rotation=20, ha="right")
    ax2 = ax.twinx()
    ax2.plot(x, r["pct_1_2_star"].astype(float), color=_RED, marker="o", label="1-2 star share")
    ax2.set_ylim(0, 100)
    ax2.set_ylabel("Share of 1-2 star reviews (%)")
    ax.set_title(f"{TAG_OBSERVED} Review scores fall as deliveries get later")
    fig.tight_layout()
    return fig
