"""The committed outputs/ match the database (Phase 11, step 19f). Read-only on olist_network: a fresh export of
the runs in config/final_runs.yaml, built in memory, equals outputs/tables/*.csv byte for byte and
outputs/run_manifest.json apart from its "export" block (time, commit). Before the first export is committed
there is nothing to compare, and the test passes without a check."""
import psycopg
import pytest

from hubnet import db
from hubnet import export as ex
from hubnet.config import load_base, project_root

ROOT = project_root()


def test_committed_outputs_equal_a_fresh_export():
    if not (ROOT / ex.OUT_DIR / ex.MANIFEST).is_file():
        return                                    # nothing exported yet (before step 19g): nothing to compare
    try:
        conn = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with conn:
        conn.read_only = True
        fresh = ex.build_export(conn, ROOT, ex.load_final_runs(ROOT), solver=ex.solver_settings(load_base(ROOT)))
        conn.rollback()
    assert ex.compare_export(fresh, ROOT / ex.OUT_DIR) == []
