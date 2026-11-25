"""Model parameters: load and validate config/parameters.yaml (decisions D5-D10).

Only inputs live in the file; derived quantities are computed elsewhere from these inputs.
External values already stored in ref tables are pointers (`ref:`) and are read from the database
with resolve_pointer(), so no number exists in two places.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from hubnet.config import ConfigError, project_root

PARAMETERS_FILE = Path("config") / "parameters.yaml"
CLASSES = ("ASM", "EXT")
REQUIRED = ("unit", "class", "source")


class ParameterError(ConfigError):
    """parameters.yaml is missing, malformed or breaks a rule."""


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of silently keeping the last one."""


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict:
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in seen:
            raise ParameterError(f"duplicate key in parameters.yaml: {key!r}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


@dataclass(frozen=True)
class RefPointer:
    view: str
    column: str
    value: dict[str, Any] | None = None
    low: dict[str, Any] | None = None
    high: dict[str, Any] | None = None

    @property
    def is_table(self) -> bool:
        return self.value is None


@dataclass(frozen=True)
class Param:
    name: str
    unit: str
    cls: str
    source: str
    value: float | None = None
    low: float | None = None
    high: float | None = None
    price_month: dt.date | None = None
    ref: RefPointer | None = None

    @property
    def is_pointer(self) -> bool:
        return self.ref is not None


def _number(name: str, key: str, raw: Any) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ParameterError(f"{name}: '{key}' must be a number, got {raw!r}")
    return float(raw)


def _parse_pointer(name: str, spec: dict) -> RefPointer:
    if any(k in spec for k in ("value", "low", "high")):
        raise ParameterError(f"{name}: a pointer must not also carry typed numbers")
    r = spec["ref"]
    if not isinstance(r, dict) or not str(r.get("view", "")).startswith("ref.") or not r.get("column"):
        raise ParameterError(f"{name}: ref needs a view in schema ref and a column")
    selectors = [r.get(k) for k in ("value", "low", "high")]
    if any(s is not None for s in selectors) and not all(isinstance(s, dict) and s for s in selectors):
        raise ParameterError(f"{name}: a scalar pointer needs value, low and high selectors")
    return RefPointer(r["view"], r["column"], r.get("value"), r.get("low"), r.get("high"))


def _parse_param(name: str, spec: Any) -> Param:
    if not isinstance(spec, dict):
        raise ParameterError(f"{name}: entry must be a mapping")
    missing = [k for k in REQUIRED if not spec.get(k)]
    if missing:
        raise ParameterError(f"{name}: missing {', '.join(missing)}")
    cls = spec["class"]
    if cls not in CLASSES:
        raise ParameterError(f"{name}: class must be one of {CLASSES}, got {cls!r}")
    if "ref" in spec:
        if cls != "EXT":
            raise ParameterError(f"{name}: only EXT parameters may point to ref tables")
        return Param(name, str(spec["unit"]), cls, str(spec["source"]), ref=_parse_pointer(name, spec))
    value = _number(name, "value", spec.get("value"))
    low = _number(name, "low", spec.get("low"))
    high = _number(name, "high", spec.get("high"))
    if not low <= value <= high:
        raise ParameterError(f"{name}: need low <= value <= high, got {low} <= {value} <= {high}")
    price_month = spec.get("price_month")
    if price_month is not None and not isinstance(price_month, dt.date):
        raise ParameterError(f"{name}: price_month must be a date (YYYY-MM-01)")
    return Param(name, str(spec["unit"]), cls, str(spec["source"]), value, low, high, price_month)


def load_parameters(root: Path | None = None) -> dict[str, Param]:
    """Read and validate parameters.yaml; raise ParameterError on any rule violation."""
    root = root or project_root()
    path = root / PARAMETERS_FILE
    if not path.exists():
        raise ParameterError(f"{path} not found")
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader) or {}
    raw = data.get("parameters")
    if not isinstance(raw, dict) or not raw:
        raise ParameterError("parameters.yaml has no 'parameters' mapping")
    return {name: _parse_param(name, spec) for name, spec in raw.items()}


def resolve_pointer(conn, param: Param, which: str = "value"):
    """Read a pointer from the database: one number (value/low/high) or, for a table pointer, every row."""
    from psycopg import sql

    if param.ref is None:
        raise ParameterError(f"{param.name}: not a pointer")
    r = param.ref
    schema, view = r.view.split(".", 1)
    query = sql.SQL("SELECT {col} FROM {tbl}").format(col=sql.Identifier(r.column), tbl=sql.Identifier(schema, view))
    if r.is_table:
        return [row[0] for row in conn.execute(query).fetchall()]
    where = getattr(r, which)
    conds = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in where)
    rows = conn.execute(query + sql.SQL(" WHERE ") + conds, list(where.values())).fetchall()
    if len(rows) != 1:
        raise ParameterError(f"{param.name}: {which} pointer matched {len(rows)} rows in {r.view}, need exactly 1")
    return rows[0][0]
