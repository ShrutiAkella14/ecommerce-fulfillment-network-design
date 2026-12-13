"""Phase 12, step 20a: load the frozen runs of config/final_runs.yaml into model.final_run (`hubnet freeze`).

The bi model views read only the runs in model.final_run, so the dashboard shows exactly the runs the export,
figures and notebooks come from. The YAML stays the only list: this table is replaced from it in one
transaction, and `hubnet freeze --check` compares the two. Database triggers refuse a run that is missing,
not PASS or of another command, and stop a frozen run from leaving PASS later. Never part of build-sql or
run-all: a fresh rebuild has other run ids.
"""
from __future__ import annotations

from collections.abc import Sequence

import psycopg

from hubnet.export import FinalRun


class FreezeError(ValueError):
    """The frozen list could not be loaded; nothing changed."""


def stored(conn: psycopg.Connection) -> list[FinalRun]:
    """model.final_run as it stands, sorted by run id."""
    return [FinalRun(int(r[0]), r[1], r[2]) for r in conn.execute(
        "SELECT run_id, command, role FROM model.final_run ORDER BY run_id").fetchall()]


def differences(listed: Sequence[FinalRun], in_db: Sequence[FinalRun]) -> list[str]:
    """What differs between config/final_runs.yaml and model.final_run (empty = the same)."""
    a, b = {r.run_id: r for r in listed}, {r.run_id: r for r in in_db}
    out = [f"run {i} is in final_runs.yaml but not in model.final_run" for i in sorted(set(a) - set(b))]
    out += [f"run {i} is in model.final_run but not in final_runs.yaml" for i in sorted(set(b) - set(a))]
    out += [f"run {i} differs: yaml ({a[i].command}, {a[i].role}) vs table ({b[i].command}, {b[i].role})"
            for i in sorted(set(a) & set(b)) if a[i] != b[i]]
    return out


def freeze(conn: psycopg.Connection, final: Sequence[FinalRun]) -> list[FinalRun]:
    """Replace model.final_run with `final` inside the caller's transaction; the caller commits.

    A trigger refusal (run missing, not PASS, other command) raises FreezeError; the caller rolls back.
    """
    conn.execute("DELETE FROM model.final_run")
    try:
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO model.final_run (run_id, command, role) VALUES (%s, %s, %s)",
                            [(r.run_id, r.command, r.role) for r in final])
    except (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation) as exc:
        raise FreezeError(exc.diag.message_primary or str(exc)) from exc
    return stored(conn)
