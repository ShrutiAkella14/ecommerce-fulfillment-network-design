"""`hubnet freeze` storage on the TEST database (Phase 12, step 20a): model.final_run is replaced from the frozen
list; a run that is missing, not PASS or of another command is refused and nothing changes; a frozen run cannot
leave PASS afterwards. Every row is rolled back."""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from hubnet import db
from hubnet import freeze as fz
from hubnet.config import project_root
from hubnet.export import FinalRun
from hubnet.model_store import finish_run, start_run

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
        connection.execute("DELETE FROM model.final_run")
        yield connection
    finally:
        connection.rollback()
        connection.close()


def _run(conn, command: str, status: str | None = "PASS") -> int:
    run_id = start_run(conn, command, REPO)
    if status:
        finish_run(conn, run_id, status, "test")
    return run_id


def test_freeze_replaces_the_table_with_the_list(conn):
    a, b, c = _run(conn, "inputs"), _run(conn, "scenarios"), _run(conn, "kpis")
    first = fz.freeze(conn, [FinalRun(a, "inputs", "net inputs"), FinalRun(b, "scenarios", "scenarios")])
    assert [r.run_id for r in first] == [a, b]
    second = fz.freeze(conn, [FinalRun(c, "kpis", "delivery KPIs"), FinalRun(b, "scenarios", "scenarios v2")])
    assert second == [FinalRun(b, "scenarios", "scenarios v2"), FinalRun(c, "kpis", "delivery KPIs")]
    assert fz.differences(second, fz.stored(conn)) == []


@pytest.mark.parametrize("case, message", [
    ("fail", "status FAIL, not PASS"),
    ("unfinished", "status unfinished, not PASS"),
    ("command", "model.run says inputs, the list says kpis"),
    ("missing", "not in model.run"),
])
def test_freeze_refuses_a_bad_run(conn, case, message):
    good = _run(conn, "scenarios")
    if case == "missing":
        bad = FinalRun(10**9, "inputs", "x")
    else:
        run_id = _run(conn, "inputs", {"fail": "FAIL", "unfinished": None, "command": "PASS"}[case])
        bad = FinalRun(run_id, "kpis" if case == "command" else "inputs", "x")
    conn.execute("SAVEPOINT before")
    with pytest.raises(fz.FreezeError, match=message):
        fz.freeze(conn, [FinalRun(good, "scenarios", "s"), bad])
    conn.execute("ROLLBACK TO SAVEPOINT before")


def test_a_frozen_run_cannot_leave_pass_but_others_can(conn):
    frozen, other = _run(conn, "inputs"), _run(conn, "inputs")
    fz.freeze(conn, [FinalRun(frozen, "inputs", "net inputs")])
    conn.execute("UPDATE model.run SET status = 'FAIL' WHERE run_id = %s", (other,))
    conn.execute("SAVEPOINT before")
    with pytest.raises(psycopg.errors.CheckViolation, match=f"run {frozen} is frozen"):
        conn.execute("UPDATE model.run SET status = 'FAIL' WHERE run_id = %s", (frozen,))
    conn.execute("ROLLBACK TO SAVEPOINT before")
    conn.execute("UPDATE model.run SET note = 'notes may change' WHERE run_id = %s", (frozen,))
