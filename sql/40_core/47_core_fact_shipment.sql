-- 47_core_fact_shipment.sql
-- Core shipment fact: one row per parcel = order x seller (Phase 5, step 6f).
--
-- Grain (F1-F2): freight is charged per unit row and the shipping deadline belongs to
-- the order x seller pair, so a shipment is the sum of its unit rows.
--   money       item_value, freight_paid = sums of core.fact_order_item
--   weight      box rule: billable_kg = max(sum actual kg, sum cubic kg)
--               kg_source: observed | imputed (any unit filled from a category median)
--                          | excluded (any unit with no weight; kg left blank)
--   deadline    dispatch_on_time = carrier handoff <= deadline, only for single-seller,
--               non-outlier shipments with a valid carrier time (F3, S09); else blank
--   distance    great-circle km from seller zip to customer zip (core.fn_haversine_km);
--               circuity is applied later in Python. NOT NULL: a missing coordinate
--               fails the build (blocks the version-1 zero/missing distance error).
--   geo_ok      neither end uses the state_median fallback
-- Include flags (exclusion is a flag, never a delete):
--   include_in_flows        delivered, base year, kg known          -> model demand
--   include_in_freight_fit  delivered, analysis window, freight > 0,
--                           kg fully observed, geo_ok               -> freight model
--   include_in_transit_fit  delivered, analysis window, order in the lead-time
--                           decomposition (single seller, valid carrier time), geo_ok
-- "Delivered" means status delivered with a delivery date (core.fact_order).

DROP TABLE IF EXISTS core.fact_shipment CASCADE;

CREATE TABLE core.fact_shipment (
    order_id                text           NOT NULL REFERENCES core.fact_order (order_id),
    seller_id               text           NOT NULL REFERENCES core.dim_seller (seller_id),
    customer_id             text           NOT NULL REFERENCES core.dim_customer (customer_id),
    purchase_date           date           NOT NULL REFERENCES core.dim_date (date_key),
    origin_zip              char(5)        NOT NULL,
    origin_cep3             char(3)        NOT NULL,
    origin_state            char(2)        NOT NULL,
    origin_region           text           NOT NULL,
    dest_zip                char(5)        NOT NULL,
    dest_cep3               char(3)        NOT NULL,
    dest_state              char(2)        NOT NULL,
    dest_region             text           NOT NULL,
    same_state              boolean        NOT NULL,
    n_items                 integer        NOT NULL CHECK (n_items >= 1),
    item_value              numeric(12,2)  NOT NULL CHECK (item_value > 0),
    freight_paid            numeric(12,2)  NOT NULL CHECK (freight_paid >= 0),
    actual_kg               numeric(14,4)  CHECK (actual_kg > 0),
    cubic_kg                numeric(14,4)  CHECK (cubic_kg > 0),
    billable_kg             numeric(14,4),
    kg_source               text           NOT NULL
                            CHECK (kg_source IN ('observed', 'imputed', 'excluded')),
    shipping_limit_ts       timestamp      NOT NULL,
    is_limit_outlier        boolean        NOT NULL,
    dispatch_on_time        boolean,
    distance_km             numeric(10,3)  NOT NULL CHECK (distance_km >= 0),
    geo_ok                  boolean        NOT NULL,
    is_delivered            boolean        NOT NULL,
    is_analysis_window      boolean        NOT NULL,
    is_base_year            boolean        NOT NULL,
    include_in_flows        boolean        NOT NULL,
    include_in_freight_fit  boolean        NOT NULL,
    include_in_transit_fit  boolean        NOT NULL,
    PRIMARY KEY (order_id, seller_id),
    CHECK ((kg_source = 'excluded') = (actual_kg IS NULL)),
    CHECK ((actual_kg IS NULL) = (billable_kg IS NULL)),
    CHECK (billable_kg IS NULL OR (billable_kg >= actual_kg AND billable_kg >= cubic_kg)),
    CHECK (NOT include_in_flows OR (is_delivered AND is_base_year AND actual_kg IS NOT NULL))
);

WITH units AS (
    SELECT i.order_id,
           i.seller_id,
           count(*)                AS n_items,
           sum(i.price)            AS item_value,
           sum(i.freight_value)    AS freight_paid,
           sum(p.weight_kg)        AS sum_weight_kg,
           sum(p.cubic_kg)         AS sum_cubic_kg,
           bool_or(p.weight_source = 'excluded' OR p.dims_source = 'excluded')
                                   AS any_excluded,
           bool_or(p.weight_source = 'category_median' OR p.dims_source = 'category_median')
                                   AS any_imputed,
           min(i.shipping_limit_ts) AS shipping_limit_ts,
           bool_or(i.is_limit_outlier) AS is_limit_outlier
    FROM core.fact_order_item i
    JOIN core.dim_product p ON p.product_id = i.product_id
    GROUP BY i.order_id, i.seller_id
),
s AS (
    SELECT u.order_id,
           u.seller_id,
           o.customer_id,
           o.purchase_date,
           sl.zip_prefix   AS origin_zip,
           sl.cep3         AS origin_cep3,
           sl.state        AS origin_state,
           sl.region_code  AS origin_region,
           cu.zip_prefix   AS dest_zip,
           cu.cep3         AS dest_cep3,
           cu.state        AS dest_state,
           cu.region_code  AS dest_region,
           sl.state = cu.state AS same_state,
           u.n_items,
           u.item_value,
           u.freight_paid,
           CASE WHEN NOT u.any_excluded THEN u.sum_weight_kg END AS actual_kg,
           CASE WHEN NOT u.any_excluded THEN u.sum_cubic_kg END  AS cubic_kg,
           CASE WHEN NOT u.any_excluded
                THEN greatest(u.sum_weight_kg, u.sum_cubic_kg) END AS billable_kg,
           CASE WHEN u.any_excluded THEN 'excluded'
                WHEN u.any_imputed  THEN 'imputed'
                ELSE 'observed' END AS kg_source,
           u.shipping_limit_ts,
           u.is_limit_outlier,
           CASE WHEN NOT o.is_multi_seller AND NOT u.is_limit_outlier
                     AND o.handoff_days IS NOT NULL
                THEN o.carrier_ts <= u.shipping_limit_ts END AS dispatch_on_time,
           round(core.fn_haversine_km(gs.lat, gs.lng, gc.lat, gc.lng)::numeric, 3)
                           AS distance_km,
           (gs.geo_source <> 'state_median' AND gc.geo_source <> 'state_median') AS geo_ok,
           o.is_delivered,
           d.is_analysis_window,
           d.is_base_year,
           o.include_in_decomposition
    FROM units u
    JOIN core.fact_order   o  ON o.order_id     = u.order_id
    JOIN core.dim_seller   sl ON sl.seller_id   = u.seller_id
    JOIN core.dim_customer cu ON cu.customer_id = o.customer_id
    JOIN core.dim_geo_zip  gs ON gs.zip_prefix  = sl.zip_prefix
    JOIN core.dim_geo_zip  gc ON gc.zip_prefix  = cu.zip_prefix
    JOIN core.dim_date     d  ON d.date_key     = o.purchase_date
)
INSERT INTO core.fact_shipment
SELECT order_id, seller_id, customer_id, purchase_date,
       origin_zip, origin_cep3, origin_state, origin_region,
       dest_zip, dest_cep3, dest_state, dest_region, same_state,
       n_items, item_value, freight_paid,
       actual_kg, cubic_kg, billable_kg, kg_source,
       shipping_limit_ts, is_limit_outlier, dispatch_on_time,
       distance_km, geo_ok,
       is_delivered, is_analysis_window, is_base_year,
       is_delivered AND is_base_year AND kg_source <> 'excluded',
       is_delivered AND is_analysis_window AND freight_paid > 0
           AND kg_source = 'observed' AND geo_ok,
       is_delivered AND is_analysis_window AND include_in_decomposition AND geo_ok
FROM s
ORDER BY order_id, seller_id;

CREATE INDEX ON core.fact_shipment (origin_state, dest_cep3);
CREATE INDEX ON core.fact_shipment (purchase_date);
