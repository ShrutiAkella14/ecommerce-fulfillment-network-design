"""config/scenarios.yaml (spec Sec. 14): the ten shipped scenarios load, each differs from its comparator
in exactly one factor (spec Sec. 19 test_one_factor), and broken files stop with a named message."""
import shutil

import pytest

from hubnet.config import (SCENARIO_IDS, ConfigError, load_scenarios, project_root, scenario_factors)

ROOT = project_root()


def _project(tmp_path, old=None, new=None):
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    for name in ("parameters.yaml", "base.yaml", "scenarios.yaml"):
        shutil.copy(ROOT / "config" / name, tmp_path / "config" / name)
    if old is not None:
        path = tmp_path / "config" / "scenarios.yaml"
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"test setup: {old!r} not found once"
        path.write_text(text.replace(old, new), encoding="utf-8")
    return tmp_path


def test_shipped_scenarios():
    s = load_scenarios(ROOT)
    assert tuple(s) == SCENARIO_IDS
    assert (s["S00_status_quo"].model, s["S00_status_quo"].comparator) == ("M0", None)
    assert (s["S01_base"].comparator, s["S01_base"].change_key) == ("S00_status_quo", "hubs_allowed")
    assert {s[k].comparator for k in SCENARIO_IDS[2:]} == {"S01_base"}
    assert (s["S08_service_target"].model, s["S08_service_target"].change_value) == ("M2", (10, 0.05))
    assert s["S08_service_target"].change_label == "D = 10 days, S01 share + 0.05"
    assert (s["S09_frequency_daily"].change_key, s["S09_frequency_daily"].change_value) == ("network.departures_per_week", 5.0)
    assert s["S04_parcel_rate_up_20"].change_value == 1.2 and s["S01_base"].change_label == "true"


def test_every_scenario_changes_exactly_one_factor():
    s = load_scenarios(ROOT)
    for sid, spec in s.items():
        if spec.comparator is None:
            continue
        mine, theirs = scenario_factors(s, sid), scenario_factors(s, spec.comparator)
        changed = {k for k in mine.keys() | theirs.keys() if mine.get(k) != theirs.get(k)}
        assert changed == {spec.change_key}, sid


@pytest.mark.parametrize("old, new, match", [
    ("change: {growth_case: low}", "change: {growth_case: low, adoption: 0.5}", "exactly one factor"),
    ("comparator: S01_base, change: {growth_case: high}", "comparator: S99, change: {growth_case: high}",
     "comparator must be another scenario"),
    ("{model: M2, comparator: S01_base", "{model: M1, comparator: S01_base", "runs M2"),
    ("parcel_freight_multiplier: 1.2", "parcel_freight_multiplier: 1", "changes nothing"),
    ("change: {adoption: 0.5}", "change: {adoption: 1.5}", "adoption must be in"),
    ("change: {network.departures_per_week: 5}", "change: {network.departures: 5}", "unknown factor"),
    ("change: {network.departures_per_week: 5}", "change: {network.departures_per_week: 3}", "current value"),
    ("change: {growth_case: low}", "change: {growth_case: medium}", "low or high"),
    ("d_days: 10", "d_days: 8", "d_days must be one of"),
    ("  S09_frequency_daily:", "  S10_frequency_daily:", "scenarios must be exactly"),
])
def test_broken_scenarios_fail_loudly(tmp_path, old, new, match):
    with pytest.raises(ConfigError, match=match):
        load_scenarios(_project(tmp_path, old, new))
