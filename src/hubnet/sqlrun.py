"""Rebuild the database layers after the raw load by running the project's SQL files in order.

Order: sql/00_schemas.sql, then each folder in BUILD_LAYERS, files sorted by name.
sql/10_raw is excluded on purpose: it drops and recreates the raw tables and is run only by `hubnet load`.
Everything runs in one transaction, so a failing file leaves the database unchanged.
"""

from __future__ import annotations

import logging
from pathlib import Path

from hubnet import db
from hubnet.config import project_root

logger = logging.getLogger(__name__)

BUILD_LAYERS = ("20_stg", "30_ref", "40_core", "50_mart", "60_bi", "70_model", "90_dq", "95_access")


def build_plan(root: Path) -> list[Path]:
    """The SQL files `hubnet build-sql` runs, in run order."""
    sql_dir = root / "sql"
    plan = [sql_dir / "00_schemas.sql"]
    for layer in BUILD_LAYERS:
        plan.extend(sorted((sql_dir / layer).glob("*.sql")))
    return plan


def build_all(root: Path | None = None) -> list[Path]:
    """Run every file in the build plan in one transaction; return the files that ran."""
    root = root or project_root()
    plan = build_plan(root)
    with db.connect() as conn:
        for path in plan:
            db.execute_file(conn, path)
        conn.commit()
    return plan
