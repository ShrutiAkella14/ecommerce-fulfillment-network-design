"""Phase 11 (spec Sec. 21 step 19): the final figures, drawn only from the committed export (outputs/tables).

Every figure reads the CSVs written by `hubnet export`, after checking each file against the sha256 in
outputs/run_manifest.json, so a figure always matches the committed numbers. Rules (spec Sec. 17, Sec. 19):
- every title starts with a class tag: [Scenario], [Modeled] or [Forecast];
- a non-Optimal / non-Feasible point is never plotted as a value: it is shaded or named as not solved;
- a service-frontier point within 1 point of the first infeasible target is labelled as about the practical
  maximum (the Phase 10 ceiling-point rule);
- titles that state a finding are computed from the data, never typed in;
- each figure carries a source line naming the CSV files and runs it reads.
Colours follow the validated reference palette of the dataviz skill: slot 1 blue, slot 2 orange; blue / red as
the diverging pair; grey for "not solved" and for de-emphasised series.
"""
from __future__ import annotations

import functools
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

BLUE, ORANGE, RED, GREY, LIGHT = "#257de0", "#f47230", "#ec4647", "#9c9c9c", "#e7e7e7"
INK, INK2, AXIS = "#191919", "#666666", "#c2c2c2"
SOLVED = ("Optimal", "Feasible")
D_VALUES = (5, 7, 10, 14, 21)
CEILING_PTS = 1.0                      # Phase 10 ceiling-point rule: within 1 point of the first infeasible target
MILLION = 1e6
COMPONENTS = (("direct_cost", "Direct parcel"), ("last_leg_cost", "Hub last leg"),
              ("first_mile_handling_cost", "First mile + handling"), ("linehaul_cost", "Linehaul"),
              ("fixed_cost", "Hub fixed cost"))
NOT_SOLVED = {"NotApplicable": "not applicable (no hub to close at this volume)",
              "Infeasible": "infeasible: no cost", "NotSolved": "not solved: no cost", "Error": "solver error: no cost"}
SWEEP_LABEL = {"SW2": "Hub fixed-cost multiplier", "SW3": "Linehaul trip-cost multiplier",
               "SW4": "Truck load factor", "SW5": "Parcel freight multiplier",
               "SW6": "Linehaul departures per week", "SW7": "Handling + first-mile multiplier",
               "SW8": "Road circuity (road km / great-circle km)"}

STYLE = {
    "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
}


def _styled(draw):
    """Apply STYLE while one figure is drawn, leaving matplotlib's global settings untouched."""
    @functools.wraps(draw)
    def wrapper(*args, **kwargs):
        with plt.rc_context(STYLE):
            return draw(*args, **kwargs)
    return wrapper


class FigureError(ValueError):
    """The exported tables do not support a figure (missing file, changed file, unexpected content)."""


# ---------------------------------------------------------------- loading

def load_tables(out: Path, names: Sequence[str]) -> dict[str, pd.DataFrame]:
    """Read the named CSVs from out/tables after checking each against outputs/run_manifest.json."""
    manifest_path = out / "run_manifest.json"
    if not manifest_path.is_file():
        raise FigureError("outputs/run_manifest.json not found; run: hubnet export")
    sha = {t["file"]: t["sha256"] for t in json.loads(manifest_path.read_text(encoding="utf-8"))["tables"]}
    tables = {}
    for name in names:
        path = out / "tables" / f"{name}.csv"
        if name + ".csv" not in sha or not path.is_file():
            raise FigureError(f"{name}.csv is not in the export; run: hubnet export")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha[name + ".csv"]:
            raise FigureError(f"{name}.csv differs from run_manifest.json (edited after export?); run: hubnet export")
        tables[name] = pd.read_csv(path, keep_default_na=True)
    return tables


def _run_of(tables, command: str) -> int:
    runs = tables["model_run"]
    ids = runs.loc[runs["command"] == command, "run_id"].tolist()
    if len(ids) != 1:
        raise FigureError(f"expected one {command} run in the export, found {len(ids)}")
    return int(ids[0])


def _sweep_run(points: pd.DataFrame, sweep: str, runs: Sequence[int] | None = None) -> pd.DataFrame:
    rows = points[points["sweep_id"] == sweep]
    if runs is not None:
        rows = rows[rows["run_id"].isin(runs)]
    found = sorted(rows["run_id"].unique())
    if len(found) != 1:
        raise FigureError(f"expected {sweep} in exactly one run, found runs {found}")
    return rows.sort_values("point_no")


def _solved(df: pd.DataFrame) -> pd.Series:
    return df["status"].isin(SOLVED)


def _hubs(row) -> int:
    return int((row["n_hubs_s"] or 0) + (row["n_hubs_l"] or 0))


def _summary_row(summary: pd.DataFrame, run: int, scenario: str, level: str) -> pd.Series:
    rows = summary[(summary["run_id"] == run) & (summary["scenario_id"] == scenario) & (summary["volume_level"] == level)]
    if len(rows) != 1:
        raise FigureError(f"no single scenario_summary row for {scenario} at {level} in run {run}")
    return rows.iloc[0]


def _style(ax, grid: str = "y") -> None:
    ax.grid(axis=grid, color=LIGHT, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def _source(fig: Figure, text: str) -> None:
    fig.text(0.01, 0.005, f"Source: {text}", fontsize=7, color=INK2, ha="left", va="bottom")


def _title(fig: Figure, tag: str, title: str, subtitle: str = "") -> None:
    fig.suptitle(f"[{tag}] {title}", x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    if subtitle:
        fig.text(0.01, 0.935, subtitle, fontsize=8.5, color=INK2, ha="left", va="top")


def _city(name: str) -> str:
    small = {"de", "da", "do", "das", "dos", "e"}
    return " ".join(w if w in small else w.capitalize() for w in str(name).split())


def _fmt_m(x: float) -> str:
    return f"R$ {x / MILLION:,.1f}M"


# ---------------------------------------------------------------- figures

@_styled
def fig_break_even(t: Mapping[str, pd.DataFrame]) -> Figure:
    """SW1: saving of the hub network (M1) against all-direct shipping (M0) by volume multiplier."""
    scen = _run_of(t, "scenarios")
    summary = t["model_scenario_summary"]
    obs, scl = (_summary_row(summary, scen, "S00_status_quo", lv) for lv in ("observed", "scaled"))
    m0_per_v = float(obs["total_cost"]) / float(obs["volume"])
    if abs(float(scl["total_cost"]) / (float(scl["volume"]) * m0_per_v) - 1) > 1e-9:
        raise FigureError("all-direct cost is not linear in volume (S00 scaled vs observed); the saving needs M0(V)")
    sw = _sweep_run(t["model_sensitivity_point"], "SW1")
    ok = sw[_solved(sw)]
    v = ok["value"].astype(float)
    saving = 100 * (1 - ok["total_cost"].astype(float) / (v * m0_per_v))
    switches = t["model_switch_point"]
    first = switches[(switches["sweep_id"] == "SW1") & (switches["run_id"] == sw["run_id"].iloc[0])].sort_values("seq")
    fig, ax = plt.subplots(figsize=(9, 4.6))
    _style(ax)
    if len(first):
        lo, hi = float(first.iloc[0]["from_value"]), float(first.iloc[0]["to_value"])
        ax.axvspan(lo, hi, color=LIGHT, alpha=0.7, lw=0)
        ax.text(np.sqrt(lo * hi), max(saving.max(), 1) * 0.92, "first hub\nopens here", ha="center", va="top",
                fontsize=8, color=INK2)
    ax.plot(v, saving, color=BLUE, lw=2, marker="o", ms=6, zorder=3)
    prev = None
    for vi, si, (_, row) in zip(v, saving, ok.iterrows()):
        n, vec = _hubs(row), row["hub_vector"] if isinstance(row["hub_vector"], str) else ""
        if n and vec != prev:
            ax.annotate(f"{n} hubs\n{row['hub_vector'].replace(':S', '').replace(':L', ' (L)').replace(',', ', ')}",
                        (vi, si), textcoords="offset points", xytext=(-6, 8), ha="right", fontsize=7.5, color=INK)
        prev = vec
    ax.annotate(f"{saving.iloc[-1]:.1f}%", (v.iloc[-1], saving.iloc[-1]), textcoords="offset points", xytext=(0, -14),
                ha="center", fontsize=8, color=INK)
    for _, row in sw[~_solved(sw)].iterrows():
        ax.plot(row["value"], 0, marker="x", color=GREY)
    ax.axhline(0, color=AXIS, lw=0.8)
    ax.set_xscale("log")
    ax.set_xticks(v, [f"{x:g}×" for x in v])
    ax.minorticks_off()
    ax.set_xlabel("Volume multiplier V (× design-year volume)")
    ax.set_ylabel("Cost saving vs all-direct (%)")
    ax.set_ylim(bottom=min(-0.5, saving.min() - 0.5), top=max(saving.max() * 1.35, 1))
    if len(first):
        title = f"The first hub pays off between {lo:g}× and {hi:g}× today's volume"
    else:
        title = "No hub pays off at any tested volume"
    _title(fig, "Scenario", title,
           f"M1 hub network vs M0 all-direct at each volume; at V = 1 the saving is {abs(saving.iloc[0]):.1f}%. "
           f"All-direct cost = V × {_fmt_m(m0_per_v)}/yr (checked linear).")
    _source(fig, f"model_sensitivity_point.csv (SW1, run {sw['run_id'].iloc[0]}); model_switch_point.csv; "
                 f"model_scenario_summary.csv (S00, run {scen})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.9))
    return fig


@_styled
def fig_cost_bridge(t: Mapping[str, pd.DataFrame]) -> Figure:
    """S00 -> S01 at the scaled level: which cost components move when the hubs open."""
    scen = _run_of(t, "scenarios")
    s = t["model_scenario_summary"]
    a, b = _summary_row(s, scen, "S00_status_quo", "scaled"), _summary_row(s, scen, "S01_base", "scaled")
    if not (a["status"] in SOLVED and b["status"] in SOLVED):
        raise FigureError("S00 / S01 at the scaled level are not both solved")
    steps = [(label, float(b[col]) - float(a[col])) for col, label in COMPONENTS]
    labels = ["S00 all-direct"] + [lb for lb, _ in steps] + ["S01 hub network"]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    _style(ax, "x")
    y = np.arange(len(labels))[::-1]
    run_total = float(a["total_cost"])
    ax.barh(y[0], run_total / MILLION, color=GREY, height=0.6)
    ax.text(run_total / MILLION, y[0], f"  {_fmt_m(run_total)}", va="center", fontsize=8)
    for i, (label, d) in enumerate(steps, start=1):
        left = min(run_total, run_total + d) / MILLION
        ax.barh(y[i], abs(d) / MILLION, left=left, color=BLUE if d < 0 else RED, height=0.6)
        ax.text(max(run_total, run_total + d) / MILLION, y[i], f"  {'−' if d < 0 else '+'}{_fmt_m(abs(d))}",
                va="center", fontsize=8)
        run_total += d
    if abs(run_total - float(b["total_cost"])) > 1e-6 * max(1.0, run_total):
        raise FigureError("the components do not add up to the S01 total")
    ax.barh(y[-1], run_total / MILLION, color=GREY, height=0.6)
    ax.text(run_total / MILLION, y[-1], f"  {_fmt_m(run_total)}", va="center", fontsize=8)
    ax.set_yticks(y, labels)
    ax.set_xlabel("R$ million per year (design year, 2018 BRL)")
    ax.set_xlim(0, float(a["total_cost"]) / MILLION * 1.12)
    saving = float(a["total_cost"]) - float(b["total_cost"])
    _title(fig, "Scenario", f"At {a['volume']:g}× volume the hubs save {_fmt_m(saving)}/yr "
                            f"({100 * saving / float(a['total_cost']):.1f}%)",
           f"Hubs open: {b['hub_vector'].replace(':S', '').replace(',', ', ')}. "
           "Blue = cost removed, red = cost added, grey = totals.")
    _source(fig, f"model_scenario_summary.csv (S00, S01 at scaled level, run {scen})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.9))
    return fig


@_styled
def fig_scenario_impact(t: Mapping[str, pd.DataFrame]) -> Figure:
    """Each scenario's stored cost change against its comparator, at both volume levels."""
    scen = _run_of(t, "scenarios")
    s = t["model_scenario_summary"]
    s = s[(s["run_id"] == scen) & s["comparator_id"].notna()]
    order = sorted(s["scenario_id"].unique())
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True)
    for ax, level in zip(axes, ("observed", "scaled")):
        _style(ax, "x")
        rows = s[s["volume_level"] == level].set_index("scenario_id").reindex(order)
        y = np.arange(len(order))[::-1]
        vol = rows["volume"].dropna().iloc[0]
        for yi, (sid, row) in zip(y, rows.iterrows()):
            if row["status"] not in SOLVED:
                ax.text(0, yi, f"  {NOT_SOLVED.get(row['status'], row['status'])}", va="center", fontsize=7.5,
                        color=INK2)
                continue
            d = float(row["delta_cost"]) / MILLION
            ax.barh(yi, d, color=BLUE if d < 0 else RED, height=0.6)
            pct = 100 * float(row["delta_cost_pct"])
            ax.text(d, yi, f" {d:+,.1f}M ({pct:+.1f}%) vs {row['comparator_id'].split('_')[0]}", va="center",
                    ha="left" if d >= 0 else "right", fontsize=7.5)
        ax.axvline(0, color=AXIS, lw=0.8)
        ax.set_yticks(y, order)
        ax.set_title(f"{level.capitalize()} volume (V = {vol:g})", fontsize=10)
        ax.set_xlabel("Cost change vs comparator (R$ million / yr)")
        lim = np.nanmax(np.abs(rows["delta_cost"].astype(float))) / MILLION
        ax.set_xlim(-lim * 2.4, lim * 2.4)
    _title(fig, "Scenario", "What each one-factor change does to total logistics cost",
           "Blue = cheaper, red = dearer than the scenario's comparator (S00 for S01; S01 for the rest). "
           "Panels have their own scales.")
    _source(fig, f"model_scenario_summary.csv (run {scen}; delta_cost and delta_cost_pct as stored)")
    fig.tight_layout(rect=(0, 0.03, 1, 0.9))
    return fig


def frontier_points(points: pd.DataFrame, run: int, d: int) -> tuple[pd.DataFrame, float | None]:
    """Solved SW9 points of one run and D, with a ceiling flag; and the first infeasible target (or None)."""
    rows = points[(points["run_id"] == run) & (points["sweep_id"] == "SW9") & (points["d_days"] == d)]
    rows = rows.sort_values("value")
    bad = rows.loc[~_solved(rows), "value"]
    first_bad = float(bad.min()) if len(bad) else None
    ok = rows[_solved(rows)].copy()
    ok["ceiling"] = False if first_bad is None else (first_bad - ok["value"] <= CEILING_PTS / 100 + 1e-9)
    return ok, first_bad


@_styled
def fig_service_frontier(t: Mapping[str, pd.DataFrame]) -> Figure:
    """SW9: extra cost of each service target, base transit (sensitivity run) vs no further speed-up (CN-83)."""
    points, scen, var_run = t["model_sensitivity_point"], _run_of(t, "scenarios"), _run_of(t, "no-speedup")
    base_run = int(_sweep_run(points, "SW9", runs=[r for r in points["run_id"].unique() if r != var_run])
                   ["run_id"].iloc[0])
    s01 = float(_summary_row(t["model_scenario_summary"], scen, "S01_base", "scaled")["total_cost"])
    fig, axes = plt.subplots(1, len(D_VALUES), figsize=(13, 4.8))
    series = ((base_run, BLUE, "-", "o", "fitted"), (var_run, ORANGE, "--", "D", "no speed-up"))
    for ax, d in zip(axes, D_VALUES):
        _style(ax)
        data = {run: frontier_points(points, run, d) for run, *_ in series}
        normal_max = max([1.0] + [float(((ok["total_cost"] - s01) / MILLION)[~ok["ceiling"]].max())
                                  for ok, _ in data.values() if (~ok["ceiling"]).any()])
        top = normal_max * 2.0
        notes = []
        for run, color, ls, marker, name in series:
            ok, first_bad = data[run]
            x, extra = 100 * ok["value"], (ok["total_cost"].astype(float) - s01) / MILLION
            ax.plot(x[~ok["ceiling"]], extra[~ok["ceiling"]], color=color, ls=ls, lw=2, marker=marker, ms=4)
            for xi, ei in zip(x[ok["ceiling"]], extra[ok["ceiling"]]):
                shown = min(ei, top * 0.97)
                ax.plot(xi, shown, marker="^" if ei > top else marker, ms=8, mfc="white", mec=color, mew=1.5)
                notes.append(f"{'○' if marker == 'o' else '◇'} {name}: {xi:.0f}%, +{ei:,.0f}M")
            if first_bad is not None:
                ax.axvline(100 * first_bad, color=color, lw=0.8, ls=ls)
        if notes:
            ax.text(0.03, 0.86, "About the maximum:\n" + "\n".join(notes), transform=ax.transAxes, va="top",
                    fontsize=7, color=INK2)
        ax.set_ylim(-top * 0.03, top)
        ax.set_title(f"Within {d} days", fontsize=10)
        ax.set_xlabel("Service target α (%)")
        ax.xaxis.set_major_locator(plt.MaxNLocator(4, integer=True))
    axes[0].set_ylabel("Extra cost vs S01 (R$ million / yr)")
    handles = [matplotlib.lines.Line2D([], [], color=c, ls=ls, marker=m, lw=2, ms=5, label=lab)
               for lab, c, ls, m in (("Transit as fitted", BLUE, "-", "o"),
                                     ("No further speed-up (CN-83)", ORANGE, "--", "D"))]
    fig.legend(handles=handles, loc="upper right", ncol=2, fontsize=8, bbox_to_anchor=(0.995, 0.955))
    _title(fig, "Scenario", "Each extra point of on-time delivery costs more, and a ceiling comes fast",
           "M2 at V = 100. Vertical line = first infeasible target. Hollow mark = within 1 point of it (about the "
           "practical maximum); ▲ = value above the axis.")
    _source(fig, f"model_sensitivity_point.csv (SW9, runs {base_run} and {var_run}); "
                 f"model_scenario_summary.csv (S01 scaled, run {scen})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.86))
    return fig


@_styled
def fig_sensitivity(t: Mapping[str, pd.DataFrame]) -> Figure:
    """SW2-SW8 at the scaled level: M1 total cost and hubs opened across each parameter's grid."""
    points, snap = t["model_sensitivity_point"], t["model_param_snapshot"]
    sweeps = list(SWEEP_LABEL)
    fig, axes = plt.subplots(2, 4, figsize=(13, 6.4))
    min_hubs, run = None, None
    for ax, sweep in zip(axes.flat, sweeps):
        sw = _sweep_run(points, sweep)
        run = int(sw["run_id"].iloc[0])
        ok = sw[_solved(sw)]
        _style(ax)
        ax.plot(ok["value"], ok["total_cost"] / MILLION, color=BLUE, lw=2, marker="o", ms=4)
        for _, row in sw[~_solved(sw)].iterrows():
            ax.axvline(row["value"], color=GREY, lw=6, alpha=0.3)
        hubs = ok.apply(_hubs, axis=1)
        min_hubs = int(hubs.min()) if min_hubs is None else min(min_hubs, int(hubs.min()))
        prev = None
        for (_, row), n in zip(ok.iterrows(), hubs):
            if n != prev:
                ax.annotate(f"{n}", (row["value"], row["total_cost"] / MILLION), textcoords="offset points",
                            xytext=(0, 6), ha="center", fontsize=7.5, color=INK)
            prev = n
        param = sw["parameter"].iloc[0]
        base = 1.0 if param.endswith("_multiplier") else float(
            snap.loc[(snap["run_id"] == run) & (snap["param_key"] == param), "value"].iloc[0])
        ax.axvline(base, color=INK2, lw=0.8)
        ax.set_title(SWEEP_LABEL[sweep], fontsize=9)
        ax.set_xlabel(f"{sweep} value (base {base:g})", fontsize=8)
    axes.flat[0].set_ylabel("M1 total cost (R$ million / yr)")
    axes.flat[4].set_ylabel("M1 total cost (R$ million / yr)")
    note = axes.flat[-1]
    note.axis("off")
    note.text(0, 0.9, "How to read\n\n• Line: modeled total cost at V = 100\n• Grey vertical line: base value\n"
                      "• Number: hubs opened where the\n   set of hubs changes\n• Grey band: point not solved",
              va="top", fontsize=8.5, color=INK2)
    _title(fig, "Scenario", f"At 100× volume, at least {min_hubs} hub opens at every tested value of every parameter",
           "One parameter changed at a time against the S01 base network (M1).")
    _source(fig, f"model_sensitivity_point.csv (SW2-SW8, run {run}); model_param_snapshot.csv (base values)")
    fig.tight_layout(rect=(0, 0.03, 1, 0.9))
    return fig


@_styled
def fig_decision_map(t: Mapping[str, pd.DataFrame]) -> Figure:
    """DM1: number of hubs opened by volume multiplier and hub fixed-cost multiplier."""
    dm = _sweep_run(t["model_sensitivity_point"], "DM1")
    dm = dm.assign(hubs=dm.apply(lambda r: _hubs(r) if r["status"] in SOLVED else np.nan, axis=1))
    grid = dm.pivot(index="value_2", columns="value", values="hubs").sort_index(ascending=False)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    vals = grid.to_numpy(dtype=float)
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("blue", ["#f4f8fd", "#84b9f3", "#1757ac"])
    ax.imshow(vals, cmap=cmap, aspect="auto", vmin=0, vmax=max(1, np.nanmax(vals)))
    for i in range(vals.shape[0]):
        for j in range(vals.shape[1]):
            v = vals[i, j]
            ax.text(j, i, "n/s" if np.isnan(v) else f"{int(v)}", ha="center", va="center", fontsize=9,
                    color="white" if not np.isnan(v) and v >= 0.6 * np.nanmax(vals) else INK)
    ax.set_xticks(range(vals.shape[1]), [f"{c:g}×" for c in grid.columns])
    ax.set_yticks(range(vals.shape[0]), [f"{r:g}× fixed cost" for r in grid.index])
    ax.set_xlabel("Volume multiplier V")
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(length=0)
    first = {r: next((c for c in grid.columns if grid.loc[r, c] > 0), None) for r in grid.index}
    text = "; ".join(f"{r:g}× cost: from {c:g}×" if c else f"{r:g}× cost: never" for r, c in sorted(first.items()))
    _title(fig, "Scenario", "Hubs opened by volume and hub fixed cost",
           f"Cell = number of hubs in the M1 optimum (n/s = not solved). First hub: {text}.")
    _source(fig, f"model_sensitivity_point.csv (DM1, run {dm['run_id'].iloc[0]})")
    fig.tight_layout(rect=(0, 0.04, 1, 0.86))
    return fig


@_styled
def fig_hub_use(t: Mapping[str, pd.DataFrame]) -> Figure:
    """S01 at the scaled level: parcels through each opened hub and its utilization."""
    scen = _run_of(t, "scenarios")
    hubs = t["model_scenario_hub"]
    h = hubs[(hubs["run_id"] == scen) & (hubs["scenario_id"] == "S01_base") & (hubs["volume_level"] == "scaled")]
    if h.empty:
        raise FigureError("S01 at the scaled level opened no hub")
    h = h.sort_values("throughput_parcels")
    row = _summary_row(t["model_scenario_summary"], scen, "S01_base", "scaled")
    names = t["model_network_hub"].drop_duplicates("hub_id").set_index("hub_id")["city"]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    _style(ax, "x")
    y = np.arange(len(h))
    ax.barh(y, h["throughput_parcels"] / MILLION, color=BLUE, height=0.55)
    ax.barh(y, (h["capacity_parcels"] - h["throughput_parcels"]) / MILLION, left=h["throughput_parcels"] / MILLION,
            color=LIGHT, height=0.55)
    for yi, (_, r) in zip(y, h.iterrows()):
        ax.text(r["capacity_parcels"] / MILLION, yi, f"  {100 * r['utilization']:.0f}% used ({r['size']})",
                va="center", fontsize=8)
    ax.set_yticks(y, [f"{i} – {_city(names.get(i, ''))}" for i in h["hub_id"]])
    ax.set_xlabel("Parcels per year (million); grey = unused capacity")
    ax.set_xlim(0, h["capacity_parcels"].max() / MILLION * 1.25)
    busiest = h.iloc[-1]
    _title(fig, "Scenario", f"S01 at {row['volume']:g}×: {len(h)} hubs carry {100 * row['hub_share_shipments']:.0f}% "
                            f"of shipments; {busiest['hub_id']} is the busiest",
           f"Busiest hub at {100 * busiest['utilization']:.0f}% of its capacity; the rest stay below "
           f"{100 * h['utilization'].iloc[:-1].max():.0f}%.")
    _source(fig, f"model_scenario_hub.csv and model_scenario_summary.csv (S01 scaled, run {scen}); "
                 f"model_network_hub.csv (cities)")
    fig.tight_layout(rect=(0, 0.04, 1, 0.88))
    return fig


@_styled
def fig_delivery_days(t: Mapping[str, pd.DataFrame]) -> Figure:
    """K29 mean purchase-to-delivery days per scenario, base transit vs no further speed-up."""
    kpi = t["model_scenario_kpi"]
    scen, var = _run_of(t, "scenarios"), _run_of(t, "no-speedup")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True, sharex=True)
    order = sorted(kpi["scenario_id"].unique())
    y = np.arange(len(order))[::-1]
    for ax, level in zip(axes, ("observed", "scaled")):
        _style(ax, "x")
        for run, color, marker, name in ((scen, BLUE, "o", "Transit as fitted"),
                                         (var, ORANGE, "D", "No further speed-up")):
            rows = kpi[(kpi["source_run_id"] == run) & (kpi["volume_level"] == level)].set_index("scenario_id")
            pts = [(yi, rows.loc[sid, "mean_lead_days"]) for yi, sid in zip(y, order) if sid in rows.index]
            if pts:
                ax.plot([p[1] for p in pts], [p[0] for p in pts], ls="none", marker=marker, ms=7, color=color,
                        mec="white", mew=1, label=name)
        base = kpi[(kpi["source_run_id"] == scen) & (kpi["volume_level"] == level)
                   & (kpi["scenario_id"] == "S00_status_quo")]["mean_lead_days"]
        if len(base):
            ax.axvline(float(base.iloc[0]), color=INK2, lw=0.8)
        ax.set_yticks(y, order)
        ax.set_title(f"{level.capitalize()} volume", fontsize=10)
        ax.set_xlabel("Mean purchase-to-delivery days (modeled)")
    axes[1].legend(loc="lower right", fontsize=8)
    s00 = kpi[(kpi["source_run_id"] == scen) & (kpi["scenario_id"] == "S00_status_quo")]["mean_lead_days"].iloc[0]
    s00v = kpi[(kpi["source_run_id"] == var) & (kpi["scenario_id"] == "S00_status_quo")]["mean_lead_days"].iloc[0]
    _title(fig, "Modeled", f"Hubs change mean delivery time by fractions of a day; the transit assumption adds "
                           f"{s00v - s00:.2f} days",
           f"K29 per solved case (grey line = S00 all-direct, {s00:.2f} days). Missing points: case not solved "
           "or not part of the CN-83 variant.")
    _source(fig, f"model_scenario_kpi.csv (run {int(kpi['run_id'].iloc[0])}; source runs {scen} and {var})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.88))
    return fig


@_styled
def fig_forecast_accuracy(t: Mapping[str, pd.DataFrame]) -> Figure:
    """Rolling-origin MASE of the four methods, national series, by horizon; the selected method highlighted."""
    m = t["model_forecast_metric"]
    m = m[m["series"] == "ALL"]
    methods = ["naive", "ma3", "ses", "holt"]
    hs = sorted(m["h"].unique())
    selected = set(m.loc[m["selected"].astype(bool), "method"])
    fig, ax = plt.subplots(figsize=(9, 4.4))
    _style(ax)
    width = 0.8 / len(methods)
    for i, method in enumerate(methods):
        rows = m[m["method"] == method].set_index("h").reindex(hs)
        color = BLUE if method in selected else GREY
        x = np.arange(len(hs)) + (i - (len(methods) - 1) / 2) * width
        ax.bar(x, rows["mase"], width=width * 0.92, color=color)
        for xi, val in zip(x, rows["mase"]):
            ax.text(xi, val, f"{val:.2f}", ha="center", va="bottom", fontsize=7)
        for xi in x:
            ax.text(xi, -0.03, method, ha="center", va="top", fontsize=7.5,
                    color=INK if method in selected else INK2, transform=ax.get_xaxis_transform())
    ax.axhline(1, color=INK2, lw=0.8)
    ax.text(len(hs) - 0.5, 1.02, "MASE = 1 (in-sample naive)", ha="right", va="bottom", fontsize=7.5, color=INK2)
    ax.set_xticks(range(len(hs)), [f"h = {h} month{'s' if h > 1 else ''} ahead" for h in hs])
    ax.tick_params(axis="x", pad=18)
    ax.set_ylabel("MASE (lower is better)")
    best = {h: m[m["h"] == h].sort_values("mase").iloc[0]["method"] for h in hs}
    wins = all(best[h] in selected for h in hs)
    name = ", ".join(sorted(selected)).upper()
    _title(fig, "Forecast", f"{name} has the lowest error at every horizon" if wins else
           f"Selected method: {name}",
           "National monthly shipments; every method scored on the same rolling-origin pairs. Blue = selected.")
    _source(fig, f"model_forecast_metric.csv (series ALL, run {int(m['run_id'].iloc[0])})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.88))
    return fig


@_styled
def fig_model_validation(t: Mapping[str, pd.DataFrame]) -> Figure:
    """Holdout checks of the fitted models: freight MAE vs the lane baseline; transit calibration by D."""
    fe, tc = t["model_freight_fit_eval"], t["model_transit_calibration"]
    ff, tf = t["model_freight_fit"].iloc[0], t["model_transit_fit"].iloc[0]
    month = lambda s: pd.Timestamp(s).strftime("%b %Y")  # noqa: E731
    f_hold = f"{month(ff['holdout_first_month'])}-{month(ff['holdout_last_month'])}"
    t_hold = f"{month(tf['holdout_first_month'])}-{month(tf['holdout_last_month'])}"
    gates = all(bool(ff[g]) and bool(tf[g]) for g in ("gate_a_pass", "gate_b_pass", "gate_c_pass"))
    fe = fe[fe["group_key"] == "all"].set_index("model")
    tc = tc[tc["group_key"] == "all"].sort_values("d_days")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.4), gridspec_kw={"width_ratios": [1, 1.6]})
    _style(a1)
    vals = [float(fe.loc["B0", "mae"]), float(fe.loc["FM1", "mae"])]
    a1.bar([0, 1], vals, color=[GREY, BLUE], width=0.55)
    for x, v in enumerate(vals):
        a1.text(x, v, f"R$ {v:.2f}", ha="center", va="bottom", fontsize=8)
    a1.set_xticks([0, 1], ["B0 lane lookup", "FM1 fitted model"])
    a1.set_ylabel("Holdout MAE (R$ per shipment)")
    a1.set_title(f"Freight paid, holdout {f_hold}", fontsize=10)
    _style(a2)
    x = np.arange(len(tc))
    a2.plot(x, tc["observed_pct"].astype(float), color=INK2, marker="s", ms=6, lw=1.2, label="Observed")
    a2.plot(x, tc["predicted_pct"].astype(float), color=BLUE, marker="o", ms=6, lw=2, label="Predicted (TM1)")
    for xi, (_, r) in zip(x, tc.iterrows()):
        a2.text(xi, max(float(r["observed_pct"]), float(r["predicted_pct"])) + 2, f"{float(r['diff_pp']):+.1f} pp",
                ha="center", fontsize=7.5)
    a2.set_xticks(x, [f"≤ {d} days" for d in tc["d_days"]])
    a2.set_ylabel("Share of holdout parcels delivered (%)")
    a2.set_ylim(0, 105)
    a2.legend(loc="lower right", fontsize=8)
    a2.set_title(f"Transit calibration, holdout {t_hold}", fontsize=10)
    cut = 100 * (1 - vals[1] / vals[0])
    worst = float(tc["diff_pp"].astype(float).abs().max())
    _title(fig, "Modeled", f"Freight model cuts holdout error by {cut:.0f}%; transit shares within ±{worst:.1f} points",
           "Time-based holdout months, scored before the final refit. "
           + ("All Phase 6 acceptance gates (a-c) pass for both models." if gates else "Not every Phase 6 gate passes."))
    _source(fig, f"model_freight_fit_eval.csv, model_freight_fit.csv (run {int(fe['run_id'].iloc[0])}); "
                 f"model_transit_calibration.csv, model_transit_fit.csv (run {int(tc['run_id'].iloc[0])})")
    fig.tight_layout(rect=(0, 0.03, 1, 0.88))
    return fig


@dataclass(frozen=True)
class FigureSpec:
    file: str
    draw: Callable[[Mapping[str, pd.DataFrame]], Figure]
    sources: tuple[str, ...]


FIGURES = (
    FigureSpec("fig01_break_even_volume.png", fig_break_even,
               ("model_run", "model_sensitivity_point", "model_switch_point", "model_scenario_summary")),
    FigureSpec("fig02_cost_bridge_s00_s01.png", fig_cost_bridge, ("model_run", "model_scenario_summary")),
    FigureSpec("fig03_scenario_impact.png", fig_scenario_impact, ("model_run", "model_scenario_summary")),
    FigureSpec("fig04_service_frontier.png", fig_service_frontier,
               ("model_run", "model_sensitivity_point", "model_scenario_summary")),
    FigureSpec("fig05_sensitivity.png", fig_sensitivity, ("model_sensitivity_point", "model_param_snapshot")),
    FigureSpec("fig06_decision_map.png", fig_decision_map, ("model_sensitivity_point",)),
    FigureSpec("fig07_hub_use_s01.png", fig_hub_use,
               ("model_run", "model_scenario_hub", "model_scenario_summary", "model_network_hub")),
    FigureSpec("fig08_delivery_days.png", fig_delivery_days, ("model_run", "model_scenario_kpi")),
    FigureSpec("fig09_forecast_accuracy.png", fig_forecast_accuracy, ("model_forecast_metric",)),
    FigureSpec("fig10_model_validation.png", fig_model_validation,
               ("model_freight_fit_eval", "model_freight_fit", "model_transit_calibration", "model_transit_fit")),
)
FIG_DIR = "figures"
INDEX = "figures.json"


def draw_all(out: Path) -> list[tuple[FigureSpec, Figure]]:
    """Every figure, drawn in memory; nothing is written. Raises FigureError before any file is touched."""
    names = sorted({s for spec in FIGURES for s in spec.sources})
    tables = load_tables(out, names)
    drawn = []
    try:
        for spec in FIGURES:
            drawn.append((spec, spec.draw({k: tables[k] for k in spec.sources})))
    except Exception:
        for _, fig in drawn:
            plt.close(fig)
        raise
    return drawn


def figure_index(drawn: Sequence[tuple[FigureSpec, Figure]], out: Path) -> list[dict]:
    """figures.json content: file, title and the sha256 of every source CSV (from run_manifest.json)."""
    sha = {t["file"]: t["sha256"] for t in json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))["tables"]}
    return [{"file": spec.file, "title": fig._suptitle.get_text() if fig._suptitle else "",
             "sources": [{"file": f"{s}.csv", "sha256": sha[f"{s}.csv"]} for s in spec.sources]}
            for spec, fig in drawn]


def write_figures(out: Path) -> list[dict]:
    """Draw every figure from the export and write the PNGs plus figures.json (title and sources of each)."""
    drawn = draw_all(out)
    index = figure_index(drawn, out)
    fdir = out / FIG_DIR
    fdir.mkdir(parents=True, exist_ok=True)
    for spec, fig in drawn:
        fig.savefig(fdir / spec.file, dpi=150, metadata={"Software": None})
        plt.close(fig)
    (fdir / INDEX).write_bytes((json.dumps(index, indent=2, ensure_ascii=True) + "\n").encode("utf-8"))
    return index
