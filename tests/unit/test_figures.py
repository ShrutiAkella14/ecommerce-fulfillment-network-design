"""Final figures (Phase 11, step 19h): drawn only from the committed export, checked against run_manifest.json,
no unsolved point plotted as a value, finding titles computed from the data, deterministic files.
Offline: reads the committed outputs/tables (aggregate model results), never the database."""
import json
import shutil
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from hubnet import figures as fg
from hubnet.__main__ import build_parser, main
from hubnet.config import project_root

ROOT = project_root(Path(__file__).parent)
OUT = ROOT / "outputs"
ALL = sorted({s for spec in fg.FIGURES for s in spec.sources})


@pytest.fixture(scope="module")
def tables():
    return fg.load_tables(OUT, ALL)


def _copy_export(tmp_path: Path) -> Path:
    out = tmp_path / "outputs"
    (out / "tables").mkdir(parents=True)
    shutil.copy(OUT / "run_manifest.json", out / "run_manifest.json")
    for name in ALL:
        shutil.copy(OUT / "tables" / f"{name}.csv", out / "tables" / f"{name}.csv")
    return out


def test_ten_figures_each_with_declared_sources_in_the_export():
    assert len(fg.FIGURES) == 10 and len({s.file for s in fg.FIGURES}) == 10
    exported = {t["file"] for t in json.loads((OUT / "run_manifest.json").read_text())["tables"]}
    assert {f"{s}.csv" for s in ALL} <= exported


def test_load_refuses_a_changed_or_missing_file(tmp_path):
    out = _copy_export(tmp_path)
    path = out / "tables" / "model_switch_point.csv"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(fg.FigureError, match="model_switch_point.csv differs from run_manifest.json"):
        fg.load_tables(out, ["model_switch_point"])
    with pytest.raises(fg.FigureError, match="no_such_table.csv is not in the export"):
        fg.load_tables(out, ["no_such_table"])
    (out / "run_manifest.json").unlink()
    with pytest.raises(fg.FigureError, match="run_manifest.json not found"):
        fg.load_tables(out, ["model_run"])


def test_every_title_carries_a_class_tag_and_the_findings_match_the_data(tables):
    titles = {}
    for spec in fg.FIGURES:
        fig = spec.draw({k: tables[k] for k in spec.sources})
        titles[spec.file] = fig._suptitle.get_text()
        plt.close(fig)
    assert all(t.split("] ")[0] in ("[Scenario", "[Modeled", "[Forecast") for t in titles.values())
    s = tables["model_scenario_summary"]
    s00 = s[(s.run_id == 615) & (s.scenario_id == "S00_status_quo") & (s.volume_level == "scaled")].iloc[0]
    s01 = s[(s.run_id == 615) & (s.scenario_id == "S01_base") & (s.volume_level == "scaled")].iloc[0]
    saving = s00.total_cost - s01.total_cost
    assert titles["fig02_cost_bridge_s00_s01.png"] == (
        f"[Scenario] At 100× volume the hubs save R$ {saving / 1e6:,.1f}M/yr ({100 * saving / s00.total_cost:.1f}%)")
    sw = tables["model_switch_point"]
    first = sw[(sw.sweep_id == "SW1")].sort_values("seq").iloc[0]
    assert f"between {first.from_value:g}× and {first.to_value:g}×" in titles["fig01_break_even_volume.png"]
    assert titles["fig09_forecast_accuracy.png"] == "[Forecast] SES has the lowest error at every horizon"


def test_unsolved_points_are_never_plotted_as_values(tables):
    t = dict(tables)
    p = t["model_sensitivity_point"].copy()
    hit = (p.sweep_id == "SW3") & (p.value == 1.25)
    p.loc[hit, "status"] = "Infeasible"
    p.loc[hit, [c for c in p.columns if c.endswith("_cost") or c.startswith(("n_hubs", "service_"))]] = np.nan
    t["model_sensitivity_point"] = p
    fig = fg.fig_sensitivity(t)
    ax = fig.axes[1]                                                         # SW3 panel
    xs = np.concatenate([line.get_xdata() for line in ax.get_lines() if len(line.get_xdata()) > 2])
    assert 1.25 not in xs and 1.0 in xs
    plt.close(fig)


def test_frontier_flags_points_within_one_point_of_the_first_infeasible_target():
    rows = pd.DataFrame({"run_id": 1, "sweep_id": "SW9", "d_days": 10, "value": [0.70, 0.71, 0.72, 0.73, 0.74],
                         "status": ["Optimal", "Optimal", "Optimal", "Infeasible", "Infeasible"],
                         "total_cost": [1.0, 2.0, 9.0, np.nan, np.nan]})
    ok, first_bad = fg.frontier_points(rows, 1, 10)
    assert first_bad == 0.73 and ok["ceiling"].tolist() == [False, False, True]
    ok, first_bad = fg.frontier_points(rows[rows.status == "Optimal"], 1, 10)
    assert first_bad is None and not ok["ceiling"].any()


def test_break_even_refuses_a_non_linear_all_direct_cost(tables):
    t = dict(tables)
    s = t["model_scenario_summary"].copy()
    s.loc[(s.scenario_id == "S00_status_quo") & (s.volume_level == "scaled"), "total_cost"] *= 1.01
    t["model_scenario_summary"] = s
    with pytest.raises(fg.FigureError, match="not linear in volume"):
        fg.fig_break_even(t)


def test_two_renders_are_byte_identical_and_the_index_names_every_source(tmp_path):
    a, b = _copy_export(tmp_path / "a"), _copy_export(tmp_path / "b")
    index = fg.write_figures(a)
    assert fg.write_figures(b) == index
    for spec in fg.FIGURES:
        assert (a / "figures" / spec.file).read_bytes() == (b / "figures" / spec.file).read_bytes()
    manifest = {t["file"]: t["sha256"] for t in json.loads((a / "run_manifest.json").read_text())["tables"]}
    assert all(src["sha256"] == manifest[src["file"]] for item in index for src in item["sources"])
    assert json.loads((a / "figures" / "figures.json").read_text()) == index


def test_committed_figure_index_matches_the_committed_tables():
    """Once figures are committed, their titles and source hashes must match a fresh draw of the committed export."""
    path = OUT / fg.FIG_DIR / fg.INDEX
    if not path.is_file():
        return                                    # figures not committed yet (before step 19i): nothing to compare
    drawn = fg.draw_all(OUT)
    try:
        assert json.loads(path.read_text(encoding="utf-8")) == fg.figure_index(drawn, OUT)
    finally:
        for _, fig in drawn:
            plt.close(fig)


def test_cli_figures(monkeypatch, tmp_path, capsys):
    import hubnet.config as config_mod

    out = _copy_export(tmp_path)
    monkeypatch.setattr(config_mod, "project_root", lambda start=None: out.parent)
    assert build_parser().parse_args(["figures"]).command == "figures"
    assert main(["figures"]) == 0
    printed = capsys.readouterr().out
    assert "Wrote 10 figures and outputs/figures/figures.json." in printed
    assert sorted(p.name for p in (out / "figures").iterdir()) == sorted([s.file for s in fg.FIGURES] + ["figures.json"])
    (out / "tables" / "model_run.csv").write_bytes(b"x\n")
    assert main(["figures"]) == 1
    assert "figures could not be drawn (nothing written): model_run.csv differs" in capsys.readouterr().out
