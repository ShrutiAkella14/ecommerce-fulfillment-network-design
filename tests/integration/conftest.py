"""Shared fixture for the tests that write to the TEST database (Phase 10, steps 18f and 18i).

`test_db` points PGDATABASE at HUBNET_TEST_DATABASE (default olist_network_test) for one test module and
restores it afterwards, so the read-only tests in tests/sql keep reading olist_network. The name must end in
_test: these tests drop schemas or install DDL there.
"""
import os

import psycopg
import pytest

from hubnet import db

TEST_DB_ENV = "HUBNET_TEST_DATABASE"


@pytest.fixture(scope="module")
def test_db():
    name = os.environ.get(TEST_DB_ENV, "olist_network_test")
    if not name.endswith("_test"):
        pytest.fail(f"{TEST_DB_ENV}={name!r}: these tests drop schemas, so the name must end in _test")
    try:
        db.load_settings()                            # read .env first, so the override below wins
    except db.DatabaseConfigError as exc:
        pytest.skip(str(exc))
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("PGDATABASE", name)
        try:
            db.connect().close()
        except psycopg.OperationalError as exc:
            pytest.skip(f"test database {name} not available: {exc}")
        yield name
