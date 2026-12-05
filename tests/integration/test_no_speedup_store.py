"""CN-83 storage on the TEST database (Phase 10, step 18l): model.run accepts the no-speedup command and no
other new one, and the base sensitivity run for the comparison is the newest PASS run that holds SW9 points,
whatever later runs of other sweeps exist. Every row is rolled back."""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from hubnet import db
from hubnet.config import project_root
from hubnet.model_store import finish_run, latest_pass_run, latest_pass_sweep_run, start_run

REPO = project_root(Path(__file__).parent)


@pytest.fixture(scope="module")
def ddl(test_db):
    with db.connect() as conn:
        assert conn.execute("select current_database()").fetchone()[0] == test_db
        db.execute_file(conn, REPO / "sql" / "00_schemas.sql")
        db.execute_file(conn, REPO / "sql" / "70_model" / "70_model_tables.sql")
        conn.commit()
    return test_db


@pytest.fixture
def conn(ddl):
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


def _sweep_run(conn, sweep_id: str, status: str = "PASS") -> int:
    run_id = start_run(conn, "sensitivity", REPO)
    model, d_days = ("M2", 10) if sweep_id == "SW9" else ("M1", None)
    conn.execute("INSERT INTO model.sensitivity_point (run_id, sweep_id, point_no, parameter, value, volume, model, "
                 "d_days, status) VALUES (%s, %s, 1, 'x', 1.0, 100.0, %s, %s, 'Infeasible')",
                 (run_id, sweep_id, model, d_days))
    finish_run(conn, run_id, status)
    return run_id


def test_no_speedup_is_a_run_command_of_its_own(conn):
    run_id = start_run(conn, "no-speedup", REPO)
    finish_run(conn, run_id, "PASS", "all cases checked")
    assert latest_pass_run(conn, "no-speedup") == run_id
    assert latest_pass_run(conn, "scenarios") != run_id and latest_pass_run(conn, "sensitivity") != run_id
    conn.execute("SAVEPOINT bad")
    with pytest.raises(psycopg.errors.CheckViolation):
        start_run(conn, "transit-variant", REPO)
    conn.execute("ROLLBACK TO SAVEPOINT bad")


def test_base_sweep_run_is_the_newest_pass_run_with_sw9(conn):
    with_sw9 = _sweep_run(conn, "SW9")
    _sweep_run(conn, "SW9", status="FAIL")
    later_sw2 = _sweep_run(conn, "SW2")
    assert latest_pass_run(conn, "sensitivity") == later_sw2
    assert latest_pass_sweep_run(conn, "SW9") == with_sw9
    assert latest_pass_sweep_run(conn, "DM1") is None or latest_pass_sweep_run(conn, "DM1") < with_sw9
