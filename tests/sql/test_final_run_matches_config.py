"""model.final_run equals config/final_runs.yaml (Phase 12, step 20a). Read-only on olist_network. Before
`hubnet build-sql` creates the table, or before `hubnet freeze` fills it, there is nothing to compare and the
test passes without a check."""
import psycopg
import pytest

from hubnet import db
from hubnet import freeze as fz
from hubnet.config import project_root
from hubnet.export import load_final_runs


def test_frozen_table_matches_the_config():
    try:
        conn = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with conn:
        if conn.execute("SELECT to_regclass('model.final_run')").fetchone()[0] is None:
            return                                # before build-sql
        rows = fz.stored(conn)
        if not rows:
            return                                # before the first hubnet freeze
        assert fz.differences(load_final_runs(project_root()), rows) == []
        bad = conn.execute("SELECT count(*) FROM model.final_run f JOIN model.run r USING (run_id) "
                           "WHERE r.status IS DISTINCT FROM 'PASS' OR r.command <> f.command").fetchone()[0]
        assert bad == 0
