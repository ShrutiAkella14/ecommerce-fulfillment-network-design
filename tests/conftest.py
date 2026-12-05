"""Shared pytest setup (Phase 10, step 18d).

Every test in tests/sql and tests/integration needs the PostgreSQL database and gets the `db` marker, so
`pytest -m "not db"` runs the offline suite anywhere: a laptop without the data, or CI.
"""
from pathlib import Path

import pytest

DB_FOLDERS = {"sql", "integration"}
TESTS = Path(__file__).resolve().parent


def pytest_collection_modifyitems(config, items):
    for item in items:
        try:
            folder = Path(str(item.fspath)).resolve().relative_to(TESTS).parts[0]
        except ValueError:          # a test outside tests/ (none today)
            continue
        if folder in DB_FOLDERS:
            item.add_marker(pytest.mark.db)
