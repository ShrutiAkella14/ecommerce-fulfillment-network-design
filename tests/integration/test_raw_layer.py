"""Integration tests: the loaded raw layer matches the manifest.

Skipped when no database settings exist or the raw layer has not been loaded.
"""

import pytest

from hubnet import db
from hubnet.config import load_raw_manifest, project_root

MANIFEST = load_raw_manifest(project_root())


@pytest.fixture(scope="module")
def raw_loaded():
    try:
        db.load_settings()
    except db.DatabaseConfigError as exc:
        pytest.skip(str(exc))
    present = db.read_sql("select to_regclass('raw.olist_orders') is not null as present").loc[0, "present"]
    if not present:
        pytest.skip("raw layer not loaded; run `hubnet load` first")


def test_row_counts_match_manifest(raw_loaded):
    with db.connect() as conn:
        actual = {rf.table: db.count_rows(conn, "raw", rf.table) for rf in MANIFEST}
    assert actual == {rf.table: rf.rows for rf in MANIFEST}


def test_row_numbers_are_contiguous(raw_loaded):
    row = db.read_sql(
        "select min(_row_num) as lo, max(_row_num) as hi, count(*) as n from raw.olist_order_reviews"
    ).iloc[0]
    assert row["lo"] == 1 and row["hi"] == row["n"]


def test_bom_removed_from_translation_file(raw_loaded):
    first = db.read_sql(
        "select product_category_name from raw.product_category_name_translation where _row_num = 1"
    ).iloc[0, 0]
    assert first == "beleza_saude"
