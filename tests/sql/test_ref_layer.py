"""Integration tests for the ref layer (D5-D7): external reference data in base-year reais."""
from decimal import Decimal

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
        if connection.execute("select to_regclass('ref.warehouse_rent')").fetchone()[0] is None:
            pytest.skip("ref layer not built; run: hubnet build-sql")
        yield connection


def row(conn, sql):
    return tuple(conn.execute(sql).fetchone())


def test_state_region_has_27_states_in_5_regions(conn):
    counts = dict(conn.execute("select region_code, count(*) from ref.state_region group by region_code").fetchall())
    assert counts == {"N": 7, "NE": 9, "CO": 4, "SE": 4, "S": 3}


def test_price_basis_is_the_base_year_average(conn):
    assert row(conn, "select round(basis_index, 2), n_months from ref.v_price_basis") == (Decimal("4957.27"), 12)


def test_linehaul_worked_example_loaded_vs_empty_return(conn):
    assert row(conn, """
        select round((select rate_base_year from ref.v_linehaul_tariff_base_year
                      where 500 between km_from and km_to) * 500 * 5, 2),
               round((select rate_base_year from ref.v_linehaul_tariff_base_year
                      where 1000 between km_from and km_to) * 1000 * 5, 2)
    """) == (Decimal("2456.79"), Decimal("4569.63"))


def test_rent_model_values_in_base_year_reais(conn):
    roles = dict(conn.execute("""
        select model_role, round(rent_base_year, 2)
        from ref.v_warehouse_rent_base_year where model_role is not null
    """).fetchall())
    assert roles == {"base": Decimal("20.43"), "low": Decimal("15.32"), "high": Decimal("24.52")}
