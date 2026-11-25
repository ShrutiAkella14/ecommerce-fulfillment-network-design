"""Integration tests for the stg layer (Phase 4 step 4).

Covers row counts, S02-S13 flags and raw-to-stg reconciliation.
Expected values come from the Phase 2 profile, except S13: the profile compared
floats, so S13 uses exact-decimal values measured on 2026-11-24 (see setup log).
"""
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
        built = connection.execute("select to_regclass('stg.order_reviews')").fetchone()[0]
        if built is None:
            pytest.skip("stg layer not built; run: hubnet build-sql")
        yield connection


def row(conn, sql):
    return tuple(conn.execute(sql).fetchone())


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("customers", 99_441),
        ("sellers", 3_095),
        ("orders", 99_441),
        ("category_translation", 73),
        ("products", 32_951),
        ("order_items", 112_650),
        ("order_payments", 103_886),
        ("order_reviews", 98_673),
    ],
)
def test_row_counts(conn, table, expected):
    assert db.count_rows(conn, "stg", table) == expected


def test_order_flags_s06_s07(conn):
    assert row(conn, """
        select count(*) filter (where flg_delivered_no_date),
               count(*) filter (where flg_delivered_no_carrier_date),
               count(*) filter (where flg_delivered_no_approval),
               count(*) filter (where flg_canceled_with_delivery),
               count(*) filter (where flg_carrier_before_purchase),
               count(*) filter (where flg_carrier_before_approved),
               count(*) filter (where flg_delivered_before_carrier)
        from stg.orders
    """) == (8, 2, 14, 6, 166, 1_359, 23)


def test_product_flags_s11_s12(conn):
    assert row(conn, """
        select count(*) filter (where flg_weight_missing),
               count(*) filter (where flg_weight_zero),
               count(*) filter (where flg_dims_missing),
               count(*) filter (where flg_category_missing)
        from stg.products
    """) == (2, 4, 2, 610)


def test_manual_translations_cover_every_category(conn):
    assert row(conn, """
        select (select count(*) from stg.category_translation where is_manual),
               (select count(*) from stg.products p
                where p.category is not null
                  and not exists (select 1 from stg.category_translation t where t.category = p.category))
    """) == (2, 0)


def test_order_items_reconcile_with_raw(conn):
    stg = row(conn, """
        select count(*), sum(price), sum(freight_value), count(*) filter (where flg_freight_zero)
        from stg.order_items
    """)
    raw = row(conn, """
        select count(*), sum(price::numeric), sum(freight_value::numeric)
        from raw.olist_order_items
    """)
    assert stg[:3] == raw
    assert stg[3] == 383


def test_review_dedupe_accounts_for_every_raw_review(conn):
    assert row(conn, """
        select (select count(*) from stg.order_reviews),
               (select count(distinct order_id) from raw.olist_order_reviews),
               (select sum(n_reviews_raw) from stg.order_reviews),
               (select count(*) from raw.olist_order_reviews),
               (select count(*) from stg.order_reviews where n_reviews_raw > 1)
    """) == (98_673, 98_673, 99_224, 99_224, 547)


def test_orders_without_items_or_payment_s04(conn):
    assert row(conn, """
        select count(*) filter (where not exists
                   (select 1 from stg.order_items i where i.order_id = o.order_id)),
               count(*) filter (where not exists
                   (select 1 from stg.order_payments p where p.order_id = o.order_id))
        from stg.orders o
    """) == (775, 1)


def test_payment_reconciliation_s13_exact_decimals(conn):
    assert row(conn, """
        with p as (select order_id, sum(payment_value) as paid
                   from stg.order_payments group by order_id),
             i as (select order_id, sum(price + freight_value) as billed
                   from stg.order_items group by order_id)
        select count(*) filter (where paid = billed),
               count(*) filter (where abs(paid - billed) = 0.01),
               count(*) filter (where abs(paid - billed) > 0.01 and abs(paid - billed) <= 1),
               count(*) filter (where abs(paid - billed) > 1)
        from p join i using (order_id)
    """) == (98_089, 273, 54, 249)


def test_shipping_limit_outliers_s09(conn):
    assert row(conn, """
        select count(distinct (order_id, seller_id))
        from stg.order_items
        where flg_shipping_limit_outlier
    """) == (10,)
