"""config/base.yaml and config/sensitivity.yaml (spec Sec. 14, 15, 18): the shipped files load with the
spec's values, and a broken file stops with a message naming the entry."""
import shutil

import pytest

from hubnet.config import ConfigError, load_base, load_sensitivity, project_root
from hubnet.optimize.models import SolverSettings

ROOT = project_root()


def _project(tmp_path, file=None, old=None, new=None):
    """A throwaway project holding copies of the real config files, one of them edited."""
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    for name in ("parameters.yaml", "base.yaml", "sensitivity.yaml"):
        shutil.copy(ROOT / "config" / name, tmp_path / "config" / name)
    if file:
        path = tmp_path / "config" / file
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"test setup: {old!r} not found once in {file}"
        path.write_text(text.replace(old, new), encoding="utf-8")
    return tmp_path


def test_shipped_base_config_and_solver_defaults_agree():
    b = load_base(ROOT)
    assert (b.time_limit_s, b.gap_rel, b.threads, b.seed) == (600.0, 1e-4, 1, 42)
    s = SolverSettings()
    assert (s.time_limit_s, s.gap_rel, s.threads, s.seed) == (b.time_limit_s, b.gap_rel, b.threads, b.seed)
    assert b.d_values == (5, 7, 10, 14, 21)
    assert b.level("observed").volume == 1.0
    assert b.level("scaled").volume == 100.0 and "V_scale" in b.level("scaled").rationale


def test_shipped_sweep_grids_are_the_spec_grids():
    s = load_sensitivity(ROOT)
    assert list(s) == ["SW1", "SW2", "SW3", "SW4", "SW5", "SW6", "SW7", "SW8", "SW9", "DM1"]
    assert s["SW1"].values == (1, 2, 3, 5, 10, 20, 30, 50, 75, 100) and s["SW1"].volume_level is None
    assert s["SW2"].values == tuple(0.25 * i for i in range(1, 13)) and s["SW2"].target == "hub_fixed_cost"
    assert s["SW3"].values == (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0) and s["SW3"].target == "trip_cost"
    assert s["SW4"].values == (0.4, 0.5, 0.6, 0.7, 0.8, 0.9) and s["SW4"].parameter == "linehaul.load_factor"
    assert s["SW5"].values == (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4)
    assert s["SW6"].values == (1, 2, 3, 5, 6) and s["SW6"].parameter == "network.departures_per_week"
    assert s["SW7"].values == (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0) and s["SW7"].target == "parcel_cost"
    assert s["SW8"].values == (1.1, 1.2, 1.3, 1.4, 1.5) and s["SW8"].parameter == "linehaul.circuity"
    assert s["SW9"].d_values == (5, 7, 10, 14, 21) and s["SW9"].step == 0.01 and s["SW9"].values == ()
    assert s["DM1"].values == s["SW1"].values and s["DM1"].values_2 == (0.5, 1.0, 2.0)
    assert {k for k, v in s.items() if v.volume_level == "scaled"} == {f"SW{i}" for i in range(2, 10)}


@pytest.mark.parametrize("file, old, new, match", [
    ("base.yaml", "seed: 42", "seed: 4.2", "solver.seed must be an integer"),
    ("base.yaml", "seed: 42\n", "seed: 42\n  seed: 7\n", "duplicate key"),
    ("base.yaml", "d_values: [5, 7, 10, 14, 21]", "d_values: [5, 8]", "service.d_values"),
    ("base.yaml", "    volume: 1\n", "    volume: 2\n", "observed volume must be 1"),
    ("base.yaml", "    volume: 100\n", "    volume: 1\n", "scaled volume must be > 1"),
    ("sensitivity.yaml", "step: 0.25}, volume_level: scaled, purpose: \"Rent", "step: 0.3}, volume_level: scaled, purpose: \"Rent",
     "multiple of step"),
    ("sensitivity.yaml", "target: trip_cost", "target: diesel", "target must be one of"),
    ("sensitivity.yaml", "parameter: linehaul.load_factor", "parameter: linehaul.tariff", "typed key"),
    ("sensitivity.yaml", "grid: [1, 2, 3, 5, 6], volume_level: scaled", "grid: [1, 2, 3, 5, 6], volume_level: huge",
     "volume_level must be one of"),
    ("sensitivity.yaml", "grid: [1, 2, 3, 5, 10,", "grid: [2, 1, 3, 5, 10,", "strictly increasing"),
    ("sensitivity.yaml", "  SW8: {kind: parameter, parameter: linehaul.circuity", "  SWX: {kind: parameter, parameter: linehaul.circuity",
     "sweeps must be exactly"),
])
def test_broken_config_fails_loudly(tmp_path, file, old, new, match):
    root = _project(tmp_path, file, old, new)
    with pytest.raises(ConfigError, match=match):
        load_sensitivity(root)


def test_unedited_copies_load(tmp_path):
    assert load_sensitivity(_project(tmp_path))["SW6"].values == (1, 2, 3, 5, 6)
