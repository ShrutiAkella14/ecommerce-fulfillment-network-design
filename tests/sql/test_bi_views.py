"""Integration tests for the bi layer and hubnet.bi (read-only)."""
import psycopg
import pytest

from hubnet import bi, db


@pytest.fixture(scope="module")
def bi_layer():
    try:
        connection = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with connection:
        if connection.execute("select to_regclass('bi.v_dim_state')").fetchone()[0] is None:
            pytest.skip("bi layer not built; run: hubnet build-sql")
    yield


def test_bi_layer_has_13_views(bi_layer):
    # 13 views over the data; the Phase 12 model views (bi.MODEL_VIEWS) come with them once build-sql has run
    # sql/70_model/71_*, and nothing else may appear in bi.
    names = set(bi.list_views())
    assert len(names - set(bi.MODEL_VIEWS)) == 13


def test_read_view_returns_all_27_states(bi_layer):
    states = bi.read_view("v_dim_state")
    assert len(states) == 27
    assert set(states["region_code"]) == {"N", "NE", "CO", "SE", "S"}


def test_lane_view_reconciles_to_core_base_year(bi_layer):
    lanes = bi.read_view("v_lane_performance", ["shipments", "freight_paid"])
    assert list(lanes.columns) == ["shipments", "freight_paid"]
    core = db.read_sql(
        "SELECT count(*) AS n FROM core.fact_shipment WHERE is_delivered AND is_base_year"
    )
    assert int(lanes["shipments"].sum()) == int(core["n"].iloc[0])


def test_unknown_view_is_refused_with_the_list_of_views(bi_layer):
    with pytest.raises(bi.BiViewError, match="v_dim_state"):
        bi.read_view("v_does_not_exist")
