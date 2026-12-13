"""The Power BI login hubnet_bi can read the bi views and nothing else (Phase 12, step 20f). Read-only on
olist_network: privileges are checked with PostgreSQL's has_*_privilege functions, so no password is needed.
Before the admin creates the role there is nothing to check and each test passes without a check."""
import psycopg
import pytest

from hubnet import db

ROLE = "hubnet_bi"
OTHER_SCHEMAS = ("raw", "stg", "ref", "core", "mart", "model", "dq")


@pytest.fixture(scope="module")
def conn():
    try:
        connection = db.connect()
    except (db.DatabaseConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"database not available: {exc}")
    with connection:
        yield connection if connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone() else None


def test_role_is_a_plain_login(conn):
    if conn is None:
        return
    attrs = conn.execute("SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication "
                         "FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
    assert attrs == (True, False, False, False, False, False)
    owner = conn.execute("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = current_database()").fetchone()[0]
    assert not conn.execute("SELECT pg_has_role(%s, %s, 'MEMBER')", (ROLE, owner)).fetchone()[0]
    assert conn.execute("SELECT has_database_privilege(%s, current_database(), 'CONNECT')", (ROLE,)).fetchone()[0]
    assert not conn.execute("SELECT has_database_privilege(%s, current_database(), 'CREATE')", (ROLE,)).fetchone()[0]


def test_reads_every_bi_view_and_writes_none(conn):
    if conn is None:
        return
    rows = conn.execute(
        "SELECT c.relname, has_table_privilege(%s, c.oid, 'SELECT'), "
        "has_table_privilege(%s, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE') "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'bi' AND c.relkind IN ('v', 'r', 'm')", (ROLE, ROLE)).fetchall()
    assert rows
    assert [name for name, can_read, _ in rows if not can_read] == []
    assert [name for name, _, can_write in rows if can_write] == []
    assert conn.execute("SELECT has_schema_privilege(%s, 'bi', 'USAGE'), has_schema_privilege(%s, 'bi', 'CREATE')",
                        (ROLE, ROLE)).fetchone() == (True, False)


def test_cannot_reach_any_other_schema(conn):
    if conn is None:
        return
    usage = conn.execute("SELECT s FROM unnest(%s::text[]) s WHERE to_regnamespace(s) IS NOT NULL "
                         "AND has_schema_privilege(%s, s, 'USAGE')", (list(OTHER_SCHEMAS), ROLE)).fetchall()
    assert usage == []
    readable = conn.execute(
        "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'v', 'm', 'p') AND has_table_privilege(%s, c.oid, 'SELECT')",
        (list(OTHER_SCHEMAS), ROLE)).fetchall()
    assert readable == []


def test_views_recreated_by_build_sql_stay_readable(conn):
    """Default privileges: a view the owner creates in bi later is readable by hubnet_bi without a new grant."""
    if conn is None:
        return
    acl = conn.execute(
        "SELECT d.defaclacl::text FROM pg_default_acl d JOIN pg_namespace n ON n.oid = d.defaclnamespace "
        "WHERE n.nspname = 'bi' AND d.defaclobjtype = 'r'").fetchall()
    assert any(f"{ROLE}=r/" in row[0] for row in acl)
