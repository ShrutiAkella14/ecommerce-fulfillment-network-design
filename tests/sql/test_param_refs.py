"""Integration tests: every pointer in parameters.yaml resolves to the intended ref rows."""
from decimal import Decimal

import psycopg
import pytest

from hubnet import db
from hubnet.params import load_parameters, resolve_pointer


@pytest.fixture(scope="module")
def conn():
    try:
        connection = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with connection:
        if connection.execute("select to_regclass('ref.v_warehouse_rent_base_year')").fetchone()[0] is None:
            pytest.skip("ref layer not built; run: hubnet build-sql")
        yield connection


def test_rent_pointer_resolves_to_base_low_high(conn):
    rent = load_parameters()["hub.rent"]
    got = tuple(round(resolve_pointer(conn, rent, which), 2) for which in ("value", "low", "high"))
    assert got == (Decimal("20.43"), Decimal("15.32"), Decimal("24.52"))


def test_tariff_pointer_resolves_to_30_bands(conn):
    rates = resolve_pointer(conn, load_parameters()["linehaul.tariff"])
    assert len(rates) == 30
    assert all(r > 0 for r in rates)
