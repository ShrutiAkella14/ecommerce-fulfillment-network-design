-- 93_dq_checks_core.sql
-- dq.v_check_core: checks on the core layer (Phase 5, step 6h). Same columns as
-- dq.v_check_stg and dq.v_check_ref. rows_failed must equal 0 for PASS.
--   C01  reconciliation stg -> core -> geography: counts, cents and grams identical
--   C04  distances: no zero km between different zips; distance matrices complete
--   S14  one shipping deadline per shipment (grain)
--   S15  multi-seller orders (F3) never reach the transit fit or dispatch KPI
--   S16  flows only in the base year; fits only in the analysis window
--   S17  right-censoring in the last analysis month is Jul 2018: 60 shipped, 6,159 delivered (CN-69; F16 Aug 2018: 47 / 6,351)
--   S18  hub candidates keyed and located by zip, city text only a label
-- Money gaps are in cents and kg gaps in grams, so a gap is an integer count.
-- The last analysis month is read from core.dim_date (no date repeated here).

CREATE OR REPLACE VIEW dq.v_check_core AS
WITH lm AS (
    SELECT max(month_start) AS m FROM core.dim_date WHERE is_analysis_window
),
m AS (
    SELECT
      (SELECT count(*) FROM stg.orders)                  AS stg_orders,
      (SELECT count(*) FROM core.fact_order)             AS core_orders,
      (SELECT count(*) FROM stg.order_items)             AS stg_items,
      (SELECT count(*) FROM core.fact_order_item)        AS core_items,
      (SELECT coalesce(sum(price), 0) FROM stg.order_items)               AS stg_price,
      (SELECT coalesce(sum(price), 0) FROM core.fact_order_item)          AS core_price,
      (SELECT coalesce(sum(freight_value), 0) FROM stg.order_items)       AS stg_freight,
      (SELECT coalesce(sum(freight_value), 0) FROM core.fact_order_item)  AS core_freight,
      (SELECT count(*) FROM stg.products)                AS stg_products,
      (SELECT count(*) FROM core.dim_product)            AS core_products,
      (SELECT count(*) FROM stg.customers)               AS stg_customers,
      (SELECT count(*) FROM core.dim_customer)           AS core_customers,
      (SELECT count(*) FROM stg.sellers)                 AS stg_sellers,
      (SELECT count(*) FROM core.dim_seller)             AS core_sellers,
      (SELECT count(*) FROM (SELECT DISTINCT order_id, seller_id
                             FROM core.fact_order_item) p)                AS item_pairs,
      (SELECT count(*) FROM core.fact_shipment)                           AS shipments,
      (SELECT coalesce(sum(n_items), 0) FROM core.fact_shipment)          AS shipment_units,
      (SELECT coalesce(sum(freight_paid), 0) FROM core.fact_shipment)     AS shipment_freight,
      (SELECT count(*) FROM core.fact_shipment WHERE include_in_flows)    AS flows,
      (SELECT coalesce(sum(actual_kg), 0) FROM core.fact_shipment
        WHERE include_in_flows)                                           AS flows_kg,
      (SELECT count(*) FROM core.fact_shipment
        WHERE is_delivered AND is_base_year)                              AS by_delivered,
      (SELECT count(*) FROM core.fact_shipment
        WHERE is_delivered AND is_base_year AND kg_source = 'excluded')   AS by_kg_excluded,
      (SELECT coalesce(sum(base_year_kg), 0) FROM core.dim_geo_cep3)      AS zones_kg,
      (SELECT coalesce(sum(base_year_kg), 0) FROM core.origin_gateway)    AS origins_kg,
      (SELECT count(*) FROM core.fact_shipment
        WHERE distance_km = 0 AND origin_zip <> dest_zip)                 AS zero_km_diff_zip,
      (SELECT count(*) FROM core.origin_gateway)         AS n_origins,
      (SELECT count(*) FROM core.hub_candidate)          AS n_hubs,
      (SELECT count(*) FROM core.dim_geo_cep3)           AS n_zones,
      (SELECT count(*) FROM core.dist_origin_hub)        AS d_origin_hub,
      (SELECT count(*) FROM core.dist_hub_cep3)          AS d_hub_cep3,
      (SELECT count(*) FROM core.dist_origin_cep3)       AS d_origin_cep3,
      (SELECT count(*) FROM (SELECT 1 FROM core.fact_order_item
                             GROUP BY order_id, seller_id
                             HAVING count(DISTINCT shipping_limit_ts) > 1) x) AS multi_deadline,
      (SELECT count(*) FROM core.fact_order WHERE is_multi_seller)        AS multi_seller_orders,
      (SELECT count(*) FROM core.fact_shipment s
         JOIN core.fact_order o ON o.order_id = s.order_id
        WHERE o.is_multi_seller
          AND (s.include_in_transit_fit OR s.dispatch_on_time IS NOT NULL)) AS multi_seller_leaks,
      (SELECT count(*) FROM core.fact_shipment
        WHERE include_in_flows AND NOT is_base_year)                      AS flows_outside_base_year,
      (SELECT count(*) FROM core.fact_shipment
        WHERE (include_in_freight_fit OR include_in_transit_fit)
          AND NOT is_analysis_window)                                     AS fits_outside_window,
      (SELECT count(*) FROM core.fact_order o, lm
        WHERE date_trunc('month', o.purchase_date) = lm.m)                AS last_month_orders,
      (SELECT count(*) FROM core.fact_order o, lm
        WHERE date_trunc('month', o.purchase_date) = lm.m
          AND o.order_status = 'shipped')                                 AS last_month_shipped,
      (SELECT count(*) FROM core.fact_order o, lm
        WHERE date_trunc('month', o.purchase_date) = lm.m
          AND o.order_status = 'delivered')                               AS last_month_delivered,
      (SELECT count(*) FROM core.hub_candidate WHERE city ~ '[^a-z '']') AS odd_candidate_cities
)
SELECT v.seq, v.check_id, v.layer, v.object, v.severity, v.rows_checked, v.rows_failed,
       '= 0'::text AS threshold,
       CASE WHEN v.rows_failed = 0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM m,
LATERAL (VALUES
    (201, 'C01', 'core', 'core.fact_order.rows_vs_stg',                  'BLOCK', m.stg_orders,    abs(m.core_orders - m.stg_orders)),
    (202, 'C01', 'core', 'core.fact_order_item.rows_vs_stg',             'BLOCK', m.stg_items,     abs(m.core_items - m.stg_items)),
    (203, 'C01', 'core', 'core.fact_order_item.price_cents_vs_stg',      'BLOCK', m.stg_items,     round(abs(m.core_price - m.stg_price) * 100)::bigint),
    (204, 'C01', 'core', 'core.fact_order_item.freight_cents_vs_stg',    'BLOCK', m.stg_items,     round(abs(m.core_freight - m.stg_freight) * 100)::bigint),
    (205, 'C01', 'core', 'core.dim_product.rows_vs_stg',                 'BLOCK', m.stg_products,  abs(m.core_products - m.stg_products)),
    (206, 'C01', 'core', 'core.dim_customer.rows_vs_stg',                'BLOCK', m.stg_customers, abs(m.core_customers - m.stg_customers)),
    (207, 'C01', 'core', 'core.dim_seller.rows_vs_stg',                  'BLOCK', m.stg_sellers,   abs(m.core_sellers - m.stg_sellers)),
    (208, 'C01', 'core', 'core.fact_shipment.rows_vs_order_seller_pairs','BLOCK', m.item_pairs,    abs(m.shipments - m.item_pairs)),
    (209, 'C01', 'core', 'core.fact_shipment.units_vs_items',            'BLOCK', m.core_items,    abs(m.shipment_units - m.core_items)),
    (210, 'C01', 'core', 'core.fact_shipment.freight_cents_vs_items',    'BLOCK', m.core_items,    round(abs(m.shipment_freight - m.core_freight) * 100)::bigint),
    (211, 'C01', 'core', 'core.fact_shipment.flows_vs_base_year_delivered_minus_excluded', 'BLOCK', m.by_delivered, abs(m.flows - (m.by_delivered - m.by_kg_excluded))),
    (212, 'C01', 'core', 'core.dim_geo_cep3.kg_grams_vs_flows',          'BLOCK', m.flows,         round(abs(m.zones_kg - m.flows_kg) * 1000)::bigint),
    (213, 'C01', 'core', 'core.origin_gateway.kg_grams_vs_flows',        'BLOCK', m.flows,         round(abs(m.origins_kg - m.flows_kg) * 1000)::bigint),
    (221, 'C04', 'core', 'core.fact_shipment.zero_km_between_different_zips', 'BLOCK', m.shipments, m.zero_km_diff_zip),
    (222, 'C04', 'core', 'core.dist_origin_hub.missing_pairs',           'BLOCK', m.n_origins * m.n_hubs,  abs(m.n_origins * m.n_hubs - m.d_origin_hub)),
    (223, 'C04', 'core', 'core.dist_hub_cep3.missing_pairs',             'BLOCK', m.n_hubs * m.n_zones,    abs(m.n_hubs * m.n_zones - m.d_hub_cep3)),
    (224, 'C04', 'core', 'core.dist_origin_cep3.missing_pairs',          'BLOCK', m.n_origins * m.n_zones, abs(m.n_origins * m.n_zones - m.d_origin_cep3)),
    (231, 'S14', 'core', 'core.fact_order_item.shipments_with_2plus_deadlines', 'BLOCK', m.item_pairs, m.multi_deadline),
    (241, 'S15', 'core', 'core.fact_order.multi_seller_orders_vs_1278',  'FLAG',  m.core_orders,   abs(m.multi_seller_orders - 1278)),
    (242, 'S15', 'core', 'core.fact_shipment.multi_seller_in_transit_fit_or_dispatch', 'FLAG', m.shipments, m.multi_seller_leaks),
    (251, 'S16', 'core', 'core.fact_shipment.flows_outside_base_year',   'FLAG',  m.shipments,     m.flows_outside_base_year),
    (252, 'S16', 'core', 'core.fact_shipment.fits_outside_analysis_window', 'FLAG', m.shipments,   m.fits_outside_window),
    (261, 'S17', 'core', 'core.fact_order.last_month_shipped_vs_60',     'FLAG',  m.last_month_orders, abs(m.last_month_shipped - 60)),
    (262, 'S17', 'core', 'core.fact_order.last_month_delivered_vs_6159', 'FLAG',  m.last_month_orders, abs(m.last_month_delivered - 6159)),
    (271, 'S18', 'core', 'core.hub_candidate.city_label_other_characters', 'INFO', m.n_hubs,      m.odd_candidate_cities)
) AS v (seq, check_id, layer, object, severity, rows_checked, rows_failed);

COMMENT ON VIEW dq.v_check_core IS 'Core-layer checks: reconciliation C01, distances C04, S14-S18';
