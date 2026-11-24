"""Integration tests: the project database is reachable and set up as the spec requires.

Skipped automatically when no database settings are available.
"""

import pytest

from hubnet import db

EXPECTED_SCHEMAS = {"raw", "stg", "ref", "core", "mart", "model", "dq", "bi"}


@pytest.fixture(scope="module")
def settings():
    try:
        return db.load_settings()
    except db.DatabaseConfigError as exc:
        pytest.skip(str(exc))


def test_connects_as_project_role(settings):
    with db.connect() as conn:
        user, database = conn.execute("select current_user, current_database()").fetchone()
    assert user == "hubnet"
    assert database == "olist_network"


def test_database_is_utf8_with_c_collation(settings):
    df = db.read_sql(
        "select pg_encoding_to_char(encoding) as encoding, datcollate, datctype "
        "from pg_database where datname = current_database()"
    )
    assert df.to_dict("records") == [{"encoding": "UTF8", "datcollate": "C", "datctype": "C"}]


def test_all_layer_schemas_exist_and_are_owned_by_hubnet(settings):
    df = db.read_sql(
        "select nspname, pg_get_userbyid(nspowner) as owner "
        "from pg_namespace where nspname = any(:names)",
        {"names": sorted(EXPECTED_SCHEMAS)},
    )
    assert set(df["nspname"]) == EXPECTED_SCHEMAS
    assert set(df["owner"]) == {"hubnet"}
