"""Status gate audit on the stored results (Phase 10, step 18i; CN-82). Read-only on olist_network: no hub,
flow or linehaul row of any stored scenario run sits under a scenario row that is not Optimal or Feasible,
and no unsolved scenario or sweep point carries a cost. Holds for every run, including those stored before
the CN-82 triggers existed."""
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
        if connection.execute("select to_regclass('model.scenario_summary')").fetchone()[0] is None:
            pytest.skip("model tables not built; run: hubnet build-sql")
        yield connection


@pytest.mark.parametrize("child", ["scenario_hub", "scenario_flow", "scenario_linehaul"])
def test_no_stored_child_row_has_an_unsolved_parent(conn, child):
    bad = conn.execute(
        f"SELECT count(*) FROM model.{child} c JOIN model.scenario_summary s USING (run_id, scenario_id, volume_level) "
        "WHERE s.status NOT IN ('Optimal', 'Feasible')").fetchone()[0]
    assert bad == 0


def test_no_stored_kpi_row_has_an_unsolved_source_case(conn):
    """CN-84: every K29 / K30 row belongs to an Optimal or Feasible case of its source run."""
    if conn.execute("select to_regclass('model.scenario_kpi')").fetchone()[0] is None:
        return                                    # table not built yet (before build-sql): no row to check
    bad = conn.execute(
        "SELECT count(*) FROM model.scenario_kpi k JOIN model.scenario_summary s "
        "ON (s.run_id, s.scenario_id, s.volume_level) = (k.source_run_id, k.scenario_id, k.volume_level) "
        "WHERE s.status NOT IN ('Optimal', 'Feasible')").fetchone()[0]
    assert bad == 0


def test_no_stored_unsolved_row_has_a_cost(conn):
    for table in ("scenario_summary", "sensitivity_point"):
        bad = conn.execute(f"SELECT count(*) FROM model.{table} WHERE status NOT IN ('Optimal', 'Feasible') "
                           "AND (total_cost IS NOT NULL OR hub_vector IS NOT NULL)").fetchone()[0]
        assert bad == 0, table
