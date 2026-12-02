-- 91_dq_checks.sql
-- dq.v_check_stg: every stg/core data-quality check (S01-S13, G2-G7), recomputed live from the current data.
-- Efficiency: each CTE scans ONE table once and returns one row of counts; LATERAL VALUES unpivots them into one row per check.
-- PASS rule: rule 'eq' -> rows_failed must EQUAL expected (0 for BLOCK rules, the documented count for FLAG/INFO);
--            rule 'le' -> gate: rows_failed must be AT MOST expected (G2: <= 1% of base-year delivered shipments).
-- R01-R03 are file checks run by `hubnet load` and logged from Python.

CREATE OR REPLACE VIEW dq.v_check_stg AS
WITH
cust AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT customer_id) AS dup_key,
           count(*) FILTER (WHERE zip_prefix !~ '^[0-9]{5}$') AS bad_zip
    FROM stg.customers
),
sell AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT seller_id) AS dup_key,
           count(*) FILTER (WHERE zip_prefix !~ '^[0-9]{5}$') AS bad_zip
    FROM stg.sellers
),
ord AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT order_id) AS dup_key,
           count(*) FILTER (WHERE flg_delivered_no_date) AS no_delivery_date,
           count(*) FILTER (WHERE flg_delivered_no_carrier_date) AS no_carrier_date,
           count(*) FILTER (WHERE flg_delivered_no_approval) AS no_approval,
           count(*) FILTER (WHERE flg_canceled_with_delivery) AS canceled_delivered,
           count(*) FILTER (WHERE flg_carrier_before_purchase) AS carrier_before_purchase,
           count(*) FILTER (WHERE flg_carrier_before_approved) AS carrier_before_approved,
           count(*) FILTER (WHERE flg_delivered_before_carrier) AS delivered_before_carrier,
           count(*) FILTER (WHERE delivered_ts < purchase_ts) AS delivered_before_purchase
    FROM stg.orders
),
item AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT (order_id, order_item_id)) AS dup_key,
           count(*) FILTER (WHERE flg_freight_zero) AS freight_zero,
           count(DISTINCT (order_id, seller_id)) AS shipments,
           count(DISTINCT (order_id, seller_id)) FILTER (WHERE flg_shipping_limit_outlier) AS limit_outlier
    FROM stg.order_items
),
prod AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT product_id) AS dup_key,
           count(*) FILTER (WHERE flg_weight_missing) AS weight_missing,
           count(*) FILTER (WHERE flg_weight_zero) AS weight_zero,
           count(*) FILTER (WHERE flg_dims_missing) AS dims_missing,
           count(*) FILTER (WHERE flg_category_missing) AS category_missing
    FROM stg.products
),
pay AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT (order_id, payment_sequential)) AS dup_key
    FROM stg.order_payments
),
rev AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE n_reviews_raw > 1) AS multi_review,
           sum(n_reviews_raw) AS sum_raw
    FROM stg.order_reviews
),
rev_raw AS (
    SELECT count(*) AS n,
           count(*) - count(DISTINCT review_id) AS dup_review_id
    FROM raw.olist_order_reviews
),
cat AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE is_manual) AS manual
    FROM stg.category_translation
),
fk AS (
    SELECT (SELECT count(*) FROM stg.order_items x
            WHERE NOT EXISTS (SELECT 1 FROM stg.orders o WHERE o.order_id = x.order_id))          AS items_orders,
           (SELECT count(*) FROM stg.order_items x
            WHERE NOT EXISTS (SELECT 1 FROM stg.products p WHERE p.product_id = x.product_id))    AS items_products,
           (SELECT count(*) FROM stg.order_items x
            WHERE NOT EXISTS (SELECT 1 FROM stg.sellers s WHERE s.seller_id = x.seller_id))       AS items_sellers,
           (SELECT count(*) FROM stg.orders x
            WHERE NOT EXISTS (SELECT 1 FROM stg.customers c WHERE c.customer_id = x.customer_id)) AS orders_customers,
           (SELECT count(*) FROM stg.order_payments x
            WHERE NOT EXISTS (SELECT 1 FROM stg.orders o WHERE o.order_id = x.order_id))          AS payments_orders,
           (SELECT count(*) FROM stg.order_reviews x
            WHERE NOT EXISTS (SELECT 1 FROM stg.orders o WHERE o.order_id = x.order_id))          AS reviews_orders,
           (SELECT count(*) FROM stg.orders x
            WHERE NOT EXISTS (SELECT 1 FROM stg.order_items i WHERE i.order_id = x.order_id))     AS orders_no_items,
           (SELECT count(*) FROM stg.orders x
            WHERE NOT EXISTS (SELECT 1 FROM stg.order_payments p WHERE p.order_id = x.order_id))  AS orders_no_payment
),
est AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE order_estimated_delivery_date::timestamp::time <> time '00:00') AS with_time
    FROM raw.olist_orders
),
s13 AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE abs(p.paid - i.billed) > 1) AS over_1_real
    FROM (SELECT order_id, sum(payment_value) AS paid FROM stg.order_payments GROUP BY order_id) p
    JOIN (SELECT order_id, sum(price + freight_value) AS billed FROM stg.order_items GROUP BY order_id) i
      ON i.order_id = p.order_id
),
geo AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE flg_out_of_bounds) AS out_of_bounds,
           count(*) FILTER (WHERE flg_exact_duplicate) AS exact_duplicate
    FROM stg.geolocation
),
zip AS (
    SELECT count(*) AS n_used,
           count(*) FILTER (WHERE geo_source = 'unresolved') AS unresolved,
           count(*) FILTER (WHERE flg_wide_spread) AS wide_spread,
           count(*) FILTER (WHERE flg_multi_state) AS multi_state,
           count(*) FILTER (WHERE flg_seller_state_mismatch) AS seller_mismatch
    FROM core.dim_geo_zip
    WHERE is_used
),
g2 AS (
    SELECT count(*) AS n,
           count(*) FILTER (WHERE gc.geo_source <> 'prefix_median' OR gs.geo_source <> 'prefix_median') AS not_exact
    FROM (SELECT DISTINCT i.order_id, i.seller_id, o.customer_id
          FROM stg.order_items i
          JOIN stg.orders o ON o.order_id = i.order_id
          WHERE o.order_status = 'delivered'
            AND o.purchase_ts >= timestamp '2017-08-01'
            AND o.purchase_ts <  timestamp '2018-08-01') s
    JOIN stg.customers c     ON c.customer_id = s.customer_id
    JOIN stg.sellers se      ON se.seller_id  = s.seller_id
    JOIN core.dim_geo_zip gc ON gc.zip_prefix = c.zip_prefix
    JOIN core.dim_geo_zip gs ON gs.zip_prefix = se.zip_prefix
)
SELECT v.seq, v.check_id, v.layer, v.object, v.severity, v.rows_checked, v.rows_failed,
       CASE v.rule WHEN 'eq' THEN '= ' ELSE '<= ' END || v.expected AS threshold,
       CASE WHEN (v.rule = 'eq' AND v.rows_failed =  v.expected)
              OR (v.rule = 'le' AND v.rows_failed <= v.expected) THEN 'PASS' ELSE 'FAIL' END AS status
FROM cust, sell, ord, item, prod, pay, rev, rev_raw, cat, fk, est, s13, geo, zip, g2,
LATERAL (VALUES
    ( 1, 'S01', 'stg',  'stg.customers.customer_id',                          'BLOCK', cust.n,         cust.dup_key,                  0::bigint, 'eq'),
    ( 2, 'S01', 'stg',  'stg.sellers.seller_id',                              'BLOCK', sell.n,         sell.dup_key,                  0,         'eq'),
    ( 3, 'S01', 'stg',  'stg.orders.order_id',                                'BLOCK', ord.n,          ord.dup_key,                   0,         'eq'),
    ( 4, 'S01', 'stg',  'stg.products.product_id',                            'BLOCK', prod.n,         prod.dup_key,                  0,         'eq'),
    ( 5, 'S01', 'stg',  'stg.order_items.(order_id,order_item_id)',           'BLOCK', item.n,         item.dup_key,                  0,         'eq'),
    ( 6, 'S01', 'stg',  'stg.order_payments.(order_id,payment_sequential)',   'BLOCK', pay.n,          pay.dup_key,                   0,         'eq'),
    ( 7, 'S02', 'raw',  'raw.olist_order_reviews.duplicate_review_id_rows',   'FLAG',  rev_raw.n,      rev_raw.dup_review_id,         814,       'eq'),
    ( 8, 'S02', 'stg',  'stg.order_reviews.orders_with_multiple_reviews',     'FLAG',  rev.n,          rev.multi_review,              547,       'eq'),
    ( 9, 'S02', 'stg',  'stg.order_reviews.reviews_unaccounted_by_dedupe',    'BLOCK', rev_raw.n,      rev_raw.n - rev.sum_raw,       0,         'eq'),
    (10, 'S03', 'stg',  'stg.order_items.order_id->stg.orders',               'BLOCK', item.n,         fk.items_orders,               0,         'eq'),
    (11, 'S03', 'stg',  'stg.order_items.product_id->stg.products',           'BLOCK', item.n,         fk.items_products,             0,         'eq'),
    (12, 'S03', 'stg',  'stg.order_items.seller_id->stg.sellers',             'BLOCK', item.n,         fk.items_sellers,              0,         'eq'),
    (13, 'S03', 'stg',  'stg.orders.customer_id->stg.customers',              'BLOCK', ord.n,          fk.orders_customers,           0,         'eq'),
    (14, 'S03', 'stg',  'stg.order_payments.order_id->stg.orders',            'BLOCK', pay.n,          fk.payments_orders,            0,         'eq'),
    (15, 'S03', 'stg',  'stg.order_reviews.order_id->stg.orders',             'BLOCK', rev.n,          fk.reviews_orders,             0,         'eq'),
    (16, 'S04', 'stg',  'stg.orders.without_items',                           'FLAG',  ord.n,          fk.orders_no_items,            775,       'eq'),
    (17, 'S04', 'stg',  'stg.orders.without_payment',                         'FLAG',  ord.n,          fk.orders_no_payment,          1,         'eq'),
    (18, 'S05', 'stg',  'stg.customers.zip_prefix',                           'BLOCK', cust.n,         cust.bad_zip,                  0,         'eq'),
    (19, 'S05', 'stg',  'stg.sellers.zip_prefix',                             'BLOCK', sell.n,         sell.bad_zip,                  0,         'eq'),
    (20, 'S06', 'stg',  'stg.orders.flg_delivered_no_date',                   'FLAG',  ord.n,          ord.no_delivery_date,          8,         'eq'),
    (21, 'S06', 'stg',  'stg.orders.flg_delivered_no_carrier_date',           'FLAG',  ord.n,          ord.no_carrier_date,           2,         'eq'),
    (22, 'S06', 'stg',  'stg.orders.flg_delivered_no_approval',               'FLAG',  ord.n,          ord.no_approval,               14,        'eq'),
    (23, 'S06', 'stg',  'stg.orders.flg_canceled_with_delivery',              'FLAG',  ord.n,          ord.canceled_delivered,        6,         'eq'),
    (24, 'S07', 'stg',  'stg.orders.flg_carrier_before_purchase',             'FLAG',  ord.n,          ord.carrier_before_purchase,   166,       'eq'),
    (25, 'S07', 'stg',  'stg.orders.flg_carrier_before_approved',             'FLAG',  ord.n,          ord.carrier_before_approved,   1359,      'eq'),
    (26, 'S07', 'stg',  'stg.orders.flg_delivered_before_carrier',            'FLAG',  ord.n,          ord.delivered_before_carrier,  23,        'eq'),
    (27, 'S07', 'stg',  'stg.orders.delivered_before_purchase',               'BLOCK', ord.n,          ord.delivered_before_purchase, 0,         'eq'),
    (28, 'S08', 'raw',  'raw.olist_orders.estimated_date_with_time_part',     'INFO',  est.n,          est.with_time,                 0,         'eq'),
    (29, 'S09', 'stg',  'stg.order_items.flg_shipping_limit_outlier(shipments)', 'FLAG', item.shipments, item.limit_outlier,          10,        'eq'),
    (30, 'S10', 'stg',  'stg.order_items.flg_freight_zero',                   'FLAG',  item.n,         item.freight_zero,             383,       'eq'),
    (31, 'S11', 'stg',  'stg.products.flg_weight_missing',                    'FLAG',  prod.n,         prod.weight_missing,           2,         'eq'),
    (32, 'S11', 'stg',  'stg.products.flg_weight_zero',                       'FLAG',  prod.n,         prod.weight_zero,              4,         'eq'),
    (33, 'S11', 'stg',  'stg.products.flg_dims_missing',                      'FLAG',  prod.n,         prod.dims_missing,             2,         'eq'),
    (34, 'S12', 'stg',  'stg.products.flg_category_missing',                  'INFO',  prod.n,         prod.category_missing,         610,       'eq'),
    (35, 'S12', 'stg',  'stg.category_translation.is_manual',                 'INFO',  cat.n,          cat.manual,                    2,         'eq'),
    (36, 'S13', 'stg',  'stg.order_payments.orders_differ_over_1_real',       'INFO',  s13.n,          s13.over_1_real,               249,       'eq'),
    (37, 'G2',  'core', 'core.dim_geo_zip.used_prefixes_unresolved',          'BLOCK', zip.n_used,     zip.unresolved,                0,         'eq'),
    (38, 'G2',  'core', 'base_year_delivered_shipments.not_prefix_median_both_ends', 'BLOCK', g2.n,   g2.not_exact,                  floor(g2.n * 0.01)::bigint, 'le'),
    (39, 'G3',  'stg',  'stg.geolocation.flg_out_of_bounds',                  'FLAG',  geo.n,          geo.out_of_bounds,             47,        'eq'),
    (40, 'G4',  'core', 'core.dim_geo_zip.flg_wide_spread(used)',             'FLAG',  zip.n_used,     zip.wide_spread,               131,       'eq'),
    (41, 'G5',  'core', 'core.dim_geo_zip.flg_multi_state(used)',             'FLAG',  zip.n_used,     zip.multi_state,               8,         'eq'),
    (42, 'G5',  'core', 'core.dim_geo_zip.flg_seller_state_mismatch(used)',   'FLAG',  zip.n_used,     zip.seller_mismatch,           33,        'eq'),
    (43, 'G7',  'stg',  'stg.geolocation.flg_exact_duplicate',                'INFO',  geo.n,          geo.exact_duplicate,           261831,    'eq')
) AS v (seq, check_id, layer, object, severity, rows_checked, rows_failed, expected, rule);

COMMENT ON VIEW dq.v_check_stg IS 'Live data-quality checks S01-S13 and G2-G7 with expected values and PASS/FAIL; logged by hubnet check';
