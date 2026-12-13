"""Read-only access to the bi layer for notebooks and reports.

Notebooks follow the same contract as Power BI: they read only the views in schema
``bi`` (``bi.v_*``), never core or mart tables. View and column names are checked
against strict patterns (lowercase letters, digits, underscores) before they are
quoted, so a typo or a malicious name cannot become SQL.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

import pandas as pd

from hubnet import db

_VIEW = re.compile(r"v_[a-z0-9_]+")
_COLUMN = re.compile(r"[a-z_][a-z0-9_]*")

_LIST_VIEWS = (
    "SELECT table_name FROM information_schema.views "
    "WHERE table_schema = 'bi' ORDER BY table_name"
)


# Phase 12 (step 20b on): the views over the frozen model runs (sql/70_model/71_bi_model_views.sql). They exist
# once `hubnet build-sql` has run with that file; until `hubnet freeze` they are empty.
MODEL_VIEWS = ("v_final_run", "v_scenario", "v_scenario_hub", "v_scenario_linehaul", "v_scenario_routing",
               "v_sensitivity", "v_switch_point", "v_forecast_line", "v_forecast_accuracy", "v_forecast_summary",
               "v_freight_validation", "v_transit_validation", "v_transit_calibration", "v_solution_check_summary",
               "v_assumption")


class BiViewError(ValueError):
    """Raised when a request names something other than an existing bi view."""


def view_query(name: str, columns: Sequence[str] | None = None) -> str:
    """Return the SELECT for one bi view, after validating every identifier."""
    if not _VIEW.fullmatch(name):
        raise BiViewError(f"not a bi view name: {name!r} (expected v_ + lowercase letters, digits, _)")
    if columns is None:
        select = "*"
    else:
        if len(columns) == 0:
            raise BiViewError("columns, when given, must not be empty")
        bad = [c for c in columns if not _COLUMN.fullmatch(c)]
        if bad:
            raise BiViewError(f"invalid column names: {bad!r}")
        select = ", ".join(f'"{c}"' for c in columns)
    return f'SELECT {select} FROM bi."{name}"'


def list_views() -> list[str]:
    """Names of the views in schema bi, sorted."""
    return db.read_sql(_LIST_VIEWS)["table_name"].tolist()


def read_view(name: str, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Read one bi view (optionally only some columns) into a DataFrame."""
    query = view_query(name, columns)
    available = list_views()
    if name not in available:
        raise BiViewError(f"bi.{name} does not exist; available: {', '.join(available)}")
    return db.read_sql(query)
