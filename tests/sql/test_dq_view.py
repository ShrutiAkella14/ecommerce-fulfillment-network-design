"""Integration tests for the data-quality layer.

Read-only on purpose: tests never write to the audit log, so dq.run holds only real runs.
"""
import psycopg
import pytest

from hubnet import db


@pytest.fixture(scope="module")
def conn():
    try:
        connection = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with connection:
        if connection.execute("select to_regclass('dq.v_check')").fetchone()[0] is None:
            pytest.skip("dq layer not built; run: hubnet build-sql")
        yield connection


def test_all_95_checks_pass_with_unique_keys(conn):
    rows = conn.execute("select check_id, object, status, layer, seq from dq.v_check").fetchall()
    assert len(rows) == 95
    assert [r for r in rows if r[2] != "PASS"] == []
    assert len({(r[0], r[1]) for r in rows}) == 95
    assert sum(1 for r in rows if r[3] == "ref") == 9
    assert sum(1 for r in rows if 201 <= r[4] <= 299) == 25
    assert sum(1 for r in rows if 301 <= r[4] <= 399) == 18


def test_check_result_has_the_spec_columns(conn):
    assert list(db.table_columns(conn, "dq", "check_result")) == [
        "run_id", "check_id", "layer", "object", "severity",
        "rows_checked", "rows_failed", "threshold", "status", "checked_at",
    ]
