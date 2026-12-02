"""Integration tests for the geolocation layer (step 3, checks G1-G7).

Skipped when no database settings exist or the geolocation tables have not been built.
"""

import pytest

from hubnet import db


@pytest.fixture(scope="module")
def geo_built():
    try:
        db.load_settings()
    except db.DatabaseConfigError as exc:
        pytest.skip(str(exc))
    present = db.read_sql("select to_regclass('core.dim_geo_zip') is not null as present").loc[0, "present"]
    if not present:
        pytest.skip("geolocation layer not built; run `hubnet load` then `hubnet build-sql`")


def test_haversine_known_values(geo_built):
    row = db.read_sql(
        "select core.fn_haversine_km(0, 0, 0, 1) as one_degree, "
        "core.fn_haversine_km(-23.5, -46.6, -23.5, -46.6) as same_point, "
        "core.fn_haversine_km(-23.5, -46.6, -22.9, -43.2) as a_to_b, "
        "core.fn_haversine_km(-22.9, -43.2, -23.5, -46.6) as b_to_a"
    ).iloc[0]
    assert abs(row["one_degree"] - 111.1951) < 1e-3
    assert row["same_point"] == 0
    assert abs(row["a_to_b"] - row["b_to_a"]) < 1e-9


def test_stg_geolocation_flag_counts(geo_built):
    row = db.read_sql(
        "select count(*) as n, "
        "count(*) filter (where flg_out_of_bounds) as out_of_bounds, "
        "count(*) filter (where flg_exact_duplicate) as duplicates "
        "from stg.geolocation"
    ).iloc[0]
    assert (row["n"], row["out_of_bounds"], row["duplicates"]) == (1000163, 47, 261831)


def test_used_prefixes_all_resolved(geo_built):
    row = db.read_sql(
        "select count(*) filter (where is_used) as used, "
        "count(*) filter (where is_used and (lat is null or geo_source = 'unresolved')) as unresolved, "
        "(select count(*) from (select customer_zip_code_prefix from raw.olist_customers "
        " union select seller_zip_code_prefix from raw.olist_sellers) u) as expected_used "
        "from core.dim_geo_zip"
    ).iloc[0]
    assert row["unresolved"] == 0
    assert row["used"] == row["expected_used"] == 15078


def test_g2_coverage_gate(geo_built):
    pct = db.read_sql(
        """
        with ship as (
          select max(c.customer_zip_code_prefix) as cust_prefix, max(s.seller_zip_code_prefix) as seller_prefix
          from raw.olist_order_items i
          join raw.olist_orders o    on o.order_id = i.order_id
          join raw.olist_customers c on c.customer_id = o.customer_id
          join raw.olist_sellers s   on s.seller_id = i.seller_id
          where o.order_status = 'delivered'
            and o.order_purchase_timestamp >= '2017-08-01'
            and o.order_purchase_timestamp <  '2018-08-01'
          group by i.order_id, i.seller_id
        )
        select 100.0 * count(*) filter (where gc.geo_source = 'prefix_median' and gs.geo_source = 'prefix_median')
               / count(*) as pct
        from ship
        join core.dim_geo_zip gc on gc.zip_prefix = ship.cust_prefix
        join core.dim_geo_zip gs on gs.zip_prefix = ship.seller_prefix
        """
    ).loc[0, "pct"]
    assert pct >= 99.0
