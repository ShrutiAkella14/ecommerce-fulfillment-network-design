"""Project paths and configuration files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


class ConfigError(RuntimeError):
    """Raised when a configuration file or the project folder cannot be used."""


def project_root(start: Path | None = None) -> Path:
    """Return the nearest folder, from ``start`` (default: current folder) upward, holding pyproject.toml."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    raise ConfigError(f"No pyproject.toml in {here} or its parents; run hubnet from inside the project folder.")


@dataclass(frozen=True)
class RawFile:
    """One entry of config/raw_files.yaml."""

    table: str
    file: str
    size_bytes: int
    sha256: str
    rows: int | None


def load_raw_manifest(root: Path) -> list[RawFile]:
    """Read config/raw_files.yaml into RawFile records."""
    path = root / "config" / "raw_files.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    files = [RawFile(**entry) for entry in data["files"]]
    if len({f.table for f in files}) != len(files):
        raise ConfigError(f"Duplicate table names in {path}")
    return files


# ---- Phase 9: run configuration (spec Sec. 14, 15, 18; decision D10) ----
# base.yaml holds what is not a model parameter: solver settings, the service horizons D and the two
# volume levels (V_scale is fixed from SW1 before any stress scenario and kept with its rationale).
# sensitivity.yaml holds the one-way sweep grids of spec Sec. 15. Both are validated here and returned
# as frozen records; a broken file stops the run with a message naming the entry.

BASE_FILE = Path("config") / "base.yaml"
SENSITIVITY_FILE = Path("config") / "sensitivity.yaml"
STORED_D = (5, 7, 10, 14, 21)               # the p_<D> columns stored in model.route_option
SWEEP_IDS = ("SW1", "SW2", "SW3", "SW4", "SW5", "SW6", "SW7", "SW8", "SW9", "DM1")
SWEEP_KINDS = ("volume", "parameter", "multiplier", "service_target", "decision_map")
MULTIPLIER_TARGETS = ("hub_fixed_cost", "trip_cost", "parcel_freight", "parcel_cost")
GRID_DECIMALS = 6
SOLVERS = ("highs", "cbc")                  # CN-80: HiGHS for every solve, CBC as a cross-check


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of silently keeping the last one."""


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict:
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in seen:
            raise ConfigError(f"duplicate key {key!r}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _read(root: Path | None, rel: Path) -> dict:
    path = (root or project_root()) / rel
    if not path.exists():
        raise ConfigError(f"{path} not found")
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader) or {}
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ConfigError(f"{rel.as_posix()}: schema_version must be 1")
    return data


def _num(where: str, raw, positive: bool = True) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ConfigError(f"{where} must be a number, got {raw!r}")
    if positive and not raw > 0:
        raise ConfigError(f"{where} must be > 0, got {raw!r}")
    return float(raw)


@dataclass(frozen=True)
class VolumeLevel:
    name: str          # 'observed' or 'scaled'
    volume: float      # volume multiplier V
    rationale: str


@dataclass(frozen=True)
class BaseConfig:
    time_limit_s: float
    gap_rel: float
    threads: int
    seed: int
    d_values: tuple[int, ...]
    volume_levels: tuple[VolumeLevel, ...]     # 'observed' first, then 'scaled' unless dropped (spec Sec. 14)
    solver: str = "highs"                       # CN-80

    def level(self, name: str) -> VolumeLevel:
        for lv in self.volume_levels:
            if lv.name == name:
                return lv
        raise ConfigError(f"no volume level {name!r} in base.yaml")


def load_base(root: Path | None = None) -> BaseConfig:
    """Read and validate config/base.yaml (solver settings, D values, volume levels)."""
    data = _read(root, BASE_FILE)
    solver = data.get("solver") or {}
    if solver.get("name") not in SOLVERS:
        raise ConfigError(f"solver.name must be one of {SOLVERS}, got {solver.get('name')!r}")
    for key in ("threads", "seed"):
        if isinstance(solver.get(key), bool) or not isinstance(solver.get(key), int):
            raise ConfigError(f"solver.{key} must be an integer, got {solver.get(key)!r}")
    if solver["threads"] < 1 or solver["seed"] < 0:
        raise ConfigError("solver.threads must be >= 1 and solver.seed >= 0")
    gap = _num("solver.gap_rel", solver.get("gap_rel"))
    if gap >= 0.01:
        raise ConfigError(f"solver.gap_rel must be < 0.01, got {gap}")
    d = (data.get("service") or {}).get("d_values")
    if (not isinstance(d, list) or not d or any(isinstance(x, bool) or not isinstance(x, int) for x in d)
            or d != sorted(set(d)) or not set(d) <= set(STORED_D)):
        raise ConfigError(f"service.d_values must be increasing integers from {STORED_D}, got {d!r}")
    levels = data.get("volume_levels") or {}
    if not isinstance(levels, dict) or set(levels) - {"observed", "scaled"} or "observed" not in levels:
        raise ConfigError("volume_levels must hold 'observed' and optionally 'scaled'")
    out = []
    for name in ("observed", "scaled"):
        if name not in levels:
            continue
        lv = levels[name] or {}
        why = str(lv.get("rationale") or "").strip()
        if not why:
            raise ConfigError(f"volume_levels.{name} needs a rationale")
        out.append(VolumeLevel(name, _num(f"volume_levels.{name}.volume", lv.get("volume")), why))
    if out[0].volume != 1:
        raise ConfigError(f"the observed volume must be 1, got {out[0].volume:g}")
    if len(out) == 2 and not out[1].volume > 1:
        raise ConfigError(f"the scaled volume must be > 1, got {out[1].volume:g}")
    return BaseConfig(_num("solver.time_limit_s", solver.get("time_limit_s")), gap, solver["threads"],
                      solver["seed"], tuple(d), tuple(out), solver["name"])


@dataclass(frozen=True)
class SweepSpec:
    sweep_id: str
    kind: str                       # one of SWEEP_KINDS
    parameter: str                  # parameters.yaml key, '<target>_multiplier', 'volume' or 'alpha'
    values: tuple[float, ...]       # grid, strictly increasing (empty for SW9: built from the data)
    volume_level: str | None        # level the sweep runs at; None when the sweep varies V itself
    target: str | None = None       # multiplier target (MULTIPLIER_TARGETS)
    values_2: tuple[float, ...] = ()    # DM1 second axis
    d_values: tuple[int, ...] = ()      # SW9 horizons D
    step: float | None = None           # SW9 alpha step
    purpose: str = ""


def _grid(where: str, raw) -> tuple[float, ...]:
    """A list of numbers, or {start, stop, step} generated with fixed rounding; strictly increasing, > 0."""
    if isinstance(raw, dict):
        start, stop, step = (_num(f"{where}.{k}", raw.get(k), positive=False) for k in ("start", "stop", "step"))
        if step <= 0 or stop < start:
            raise ConfigError(f"{where}: need step > 0 and stop >= start")
        n = (stop - start) / step
        if abs(n - round(n)) > 1e-9:
            raise ConfigError(f"{where}: (stop - start) must be a multiple of step")
        values = [round(start + i * step, GRID_DECIMALS) for i in range(int(round(n)) + 1)]
    elif isinstance(raw, list):
        values = [round(_num(f"{where}[{i}]", x, positive=False), GRID_DECIMALS) for i, x in enumerate(raw)]
    else:
        raise ConfigError(f"{where} must be a list or {{start, stop, step}}, got {raw!r}")
    if not values or any(b <= a for a, b in zip(values, values[1:])):
        raise ConfigError(f"{where} must be non-empty and strictly increasing")
    if values[0] <= 0:
        raise ConfigError(f"{where} values must be > 0")
    return tuple(values)


def load_sensitivity(root: Path | None = None, base: BaseConfig | None = None, params=None) -> dict[str, SweepSpec]:
    """Read and validate config/sensitivity.yaml against base.yaml and parameters.yaml (spec Sec. 15)."""
    data = _read(root, SENSITIVITY_FILE)
    base = base or load_base(root)
    if params is None:
        from hubnet.params import load_parameters      # local import: hubnet.params imports this module
        params = load_parameters(root)
    raw = data.get("sweeps") or {}
    if not isinstance(raw, dict) or set(raw) != set(SWEEP_IDS):
        missing = sorted(set(SWEEP_IDS) - set(raw)) if isinstance(raw, dict) else list(SWEEP_IDS)
        unknown = sorted(set(raw) - set(SWEEP_IDS)) if isinstance(raw, dict) else []
        raise ConfigError(f"sweeps must be exactly {', '.join(SWEEP_IDS)}; missing {missing}, unknown {unknown}")
    level_names = {lv.name for lv in base.volume_levels}
    out: dict[str, SweepSpec] = {}
    for sid in SWEEP_IDS:
        s = raw[sid] or {}
        kind, level, purpose = s.get("kind"), s.get("volume_level"), str(s.get("purpose") or "")
        if kind not in SWEEP_KINDS:
            raise ConfigError(f"{sid}: kind must be one of {SWEEP_KINDS}, got {kind!r}")
        if kind in ("volume", "decision_map"):
            if level is not None:
                raise ConfigError(f"{sid}: a {kind} sweep varies the volume itself; remove volume_level")
        elif level not in level_names:
            raise ConfigError(f"{sid}: volume_level must be one of {sorted(level_names)}, got {level!r}")
        where = f"{sid}.grid"
        if kind == "volume":
            out[sid] = SweepSpec(sid, kind, "volume", _grid(where, s.get("grid")), None, purpose=purpose)
        elif kind == "parameter":
            key = s.get("parameter")
            if key not in params or params[key].is_pointer:
                raise ConfigError(f"{sid}: parameter must be a typed key of parameters.yaml, got {key!r}")
            out[sid] = SweepSpec(sid, kind, key, _grid(where, s.get("grid")), level, purpose=purpose)
        elif kind == "multiplier":
            target = s.get("target")
            if target not in MULTIPLIER_TARGETS:
                raise ConfigError(f"{sid}: target must be one of {MULTIPLIER_TARGETS}, got {target!r}")
            out[sid] = SweepSpec(sid, kind, f"{target}_multiplier", _grid(where, s.get("grid")), level,
                                 target=target, purpose=purpose)
        elif kind == "service_target":
            d = base.d_values if s.get("d_values") == "all" else s.get("d_values")
            if not isinstance(d, (list, tuple)) or not d or not set(d) <= set(base.d_values):
                raise ConfigError(f"{sid}: d_values must be 'all' or a subset of {base.d_values}, got {d!r}")
            step = _num(f"{sid}.step", s.get("step"))
            if step > 0.1:
                raise ConfigError(f"{sid}: step must be <= 0.1, got {step}")
            out[sid] = SweepSpec(sid, kind, "alpha", (), level, d_values=tuple(sorted(d)), step=step, purpose=purpose)
        else:
            target = s.get("target")
            if target not in MULTIPLIER_TARGETS:
                raise ConfigError(f"{sid}: target must be one of {MULTIPLIER_TARGETS}, got {target!r}")
            volumes = out["SW1"].values if s.get("grid") == "SW1" else _grid(where, s.get("grid"))
            out[sid] = SweepSpec(sid, kind, "volume", volumes, None, target=target,
                                 values_2=_grid(f"{sid}.grid_2", s.get("grid_2")), purpose=purpose)
    return out


# ---- Phase 9: one-factor scenarios (spec Sec. 14) ----

SCENARIOS_FILE = Path("config") / "scenarios.yaml"
SCENARIO_IDS = ("S00_status_quo", "S01_base", "S02_demand_low", "S03_demand_high", "S04_parcel_rate_up_20",
                "S05_linehaul_rate_up_20", "S06_busiest_hub_down", "S07_partial_adoption_50", "S08_service_target",
                "S09_frequency_daily")
BASE_FACTORS = {"hubs_allowed": True, "growth_case": "central",
                **{f"{t}_multiplier": 1.0 for t in MULTIPLIER_TARGETS},
                "close_busiest_hub": False, "adoption": 1.0, "service_target": None}


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    model: str                      # 'M0', 'M1' or 'M2'
    comparator: str | None          # None only for the status quo
    change_key: str | None          # the one factor changed against the comparator
    change_value: object            # its value (service_target: (d_days, delta))
    question: str

    @property
    def change_label(self) -> str | None:
        """change_value as stored in scenario_summary.change_value."""
        if self.change_key is None:
            return None
        if self.change_key == "service_target":
            d, delta = self.change_value
            return f"D = {d} days, S01 share + {delta:g}"
        return str(self.change_value).lower() if isinstance(self.change_value, bool) else f"{self.change_value}"


def scenario_factors(specs: dict, scenario_id: str) -> dict:
    """Every factor of a scenario: its comparator's factors with its one change applied (S00: no hubs)."""
    s = specs[scenario_id]
    if s.comparator is None:
        return {**BASE_FACTORS, "hubs_allowed": False}
    return {**scenario_factors(specs, s.comparator), s.change_key: s.change_value}


def _change(sid: str, raw, base: BaseConfig, params) -> tuple[str, object]:
    if not isinstance(raw, dict) or len(raw) != 1:
        raise ConfigError(f"{sid}: change must hold exactly one factor, got {raw!r}")
    (key, value), = raw.items()
    if key == "hubs_allowed":
        if value is not True:
            raise ConfigError(f"{sid}: hubs_allowed can only be changed to true")
    elif key == "growth_case":
        if value not in ("low", "high"):
            raise ConfigError(f"{sid}: growth_case must be low or high, got {value!r}")
    elif key.endswith("_multiplier") and key[: -len("_multiplier")] in MULTIPLIER_TARGETS:
        value = _num(f"{sid}.{key}", value)
        if value == 1:
            raise ConfigError(f"{sid}: a multiplier of 1 changes nothing")
    elif key == "close_busiest_hub":
        if value is not True:
            raise ConfigError(f"{sid}: close_busiest_hub can only be true")
    elif key == "adoption":
        value = _num(f"{sid}.adoption", value)
        if not value < 1:
            raise ConfigError(f"{sid}: adoption must be in (0, 1), got {value:g}")
    elif key == "service_target":
        if not isinstance(value, dict) or set(value) != {"d_days", "delta"}:
            raise ConfigError(f"{sid}: service_target needs d_days and delta")
        if value["d_days"] not in base.d_values:
            raise ConfigError(f"{sid}: service_target d_days must be one of {base.d_values}, got {value['d_days']!r}")
        delta = _num(f"{sid}.delta", value["delta"])
        if delta > 0.5:
            raise ConfigError(f"{sid}: service_target delta must be <= 0.5, got {delta:g}")
        value = (int(value["d_days"]), delta)
    else:
        if key not in params or params[key].is_pointer:
            raise ConfigError(f"{sid}: unknown factor {key!r} (not a scenario factor or a typed parameter)")
        value = _num(f"{sid}.{key}", value)
        if value == params[key].value:
            raise ConfigError(f"{sid}: {key} = {value:g} is the current value; nothing changes")
    return key, value


def load_scenarios(root: Path | None = None, base: BaseConfig | None = None, params=None) -> dict[str, ScenarioSpec]:
    """Read and validate config/scenarios.yaml (spec Sec. 14): the ten scenarios, each with one change."""
    data = _read(root, SCENARIOS_FILE)
    base = base or load_base(root)
    if params is None:
        from hubnet.params import load_parameters      # local import: hubnet.params imports this module
        params = load_parameters(root)
    raw = data.get("scenarios") or {}
    if not isinstance(raw, dict) or set(raw) != set(SCENARIO_IDS):
        missing = sorted(set(SCENARIO_IDS) - set(raw)) if isinstance(raw, dict) else list(SCENARIO_IDS)
        unknown = sorted(set(raw) - set(SCENARIO_IDS)) if isinstance(raw, dict) else []
        raise ConfigError(f"scenarios must be exactly {', '.join(SCENARIO_IDS)}; missing {missing}, unknown {unknown}")
    out: dict[str, ScenarioSpec] = {}
    for sid in SCENARIO_IDS:
        s = raw[sid] or {}
        model, comp, question = s.get("model"), s.get("comparator"), str(s.get("question") or "").strip()
        if not question:
            raise ConfigError(f"{sid}: needs a question")
        if comp is None:
            if model != "M0" or "change" in s:
                raise ConfigError(f"{sid}: only the status quo (M0, no change) has no comparator")
            out[sid] = ScenarioSpec(sid, "M0", None, None, None, question)
            continue
        if comp not in raw or comp == sid:
            raise ConfigError(f"{sid}: comparator must be another scenario, got {comp!r}")
        key, value = _change(sid, s.get("change"), base, params)
        expected = "M2" if key == "service_target" else "M1"
        if model != expected:
            raise ConfigError(f"{sid}: a {key} change runs {expected}, got model {model!r}")
        if key == "hubs_allowed" and (raw[comp] or {}).get("model") != "M0":
            raise ConfigError(f"{sid}: hubs_allowed compares against the status quo (M0)")
        out[sid] = ScenarioSpec(sid, model, comp, key, value, question)
    for sid in out:                                   # comparator chains must end at the status quo
        seen, cur = set(), sid
        while out[cur].comparator is not None:
            if cur in seen:
                raise ConfigError(f"{sid}: comparator chain loops")
            seen.add(cur)
            cur = out[cur].comparator
    return out
