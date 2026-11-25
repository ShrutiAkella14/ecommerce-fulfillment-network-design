-- 55_mart_model_inputs.sql
-- The two marts Python reads (Phase 5, step 7e). Python never reads core directly.
--   mart.od_flow_base_year      MILP demand: one row per commodity k = seller state x
--                               customer CEP3 zone (spec Sec. 12), base-year flows only.
--                               Gate C03 (step 7f): its parcels and kg equal the
--                               base-year flows in core.fact_shipment exactly.
--   mart.shipment_model_frame   one fit-ready row per shipment in the freight fit OR the
--                               transit fit (spec Sec. 10-11), with features and targets.
--                               The train/holdout split is a modeling choice and lives in
--                               Python config, not here.

DROP TABLE IF EXISTS mart.od_flow_base_year CASCADE;

CREATE TABLE mart.od_flow_base_year (
    flow_id       text           NOT NULL UNIQUE,
    origin_state  char(2)        NOT NULL,
    dest_cep3     char(3)        NOT NULL,
    dest_state    char(2)        NOT NULL,
    dest_region   text           NOT NULL,
    shipments     integer        NOT NULL CHECK (shipments > 0),
    actual_kg     numeric(14,4)  NOT NULL CHECK (actual_kg > 0),
    billable_kg   numeric(14,4)  NOT NULL CHECK (billable_kg >= actual_kg),
    freight_paid  numeric(14,2)  NOT NULL,
    item_value    numeric(14,2)  NOT NULL,
    PRIMARY KEY (origin_state, dest_cep3)
);

INSERT INTO mart.od_flow_base_year
SELECT origin_state || '_' || dest_cep3,
       origin_state,
       dest_cep3,
       dest_state,
       dest_region,
       count(*),
       sum(actual_kg),
       sum(billable_kg),
       sum(freight_paid),
       sum(item_value)
FROM core.fact_shipment
WHERE include_in_flows
GROUP BY origin_state, dest_cep3, dest_state, dest_region
ORDER BY origin_state, dest_cep3;

DROP TABLE IF EXISTS mart.shipment_model_frame CASCADE;

CREATE TABLE mart.shipment_model_frame (
    order_id                text           NOT NULL,
    seller_id               text           NOT NULL,
    purchase_date           date           NOT NULL,
    purchase_month          date           NOT NULL,
    is_base_year            boolean        NOT NULL,
    origin_state            char(2)        NOT NULL,
    origin_region           text           NOT NULL,
    dest_state              char(2)        NOT NULL,
    dest_region             text           NOT NULL,
    dest_cep3               char(3)        NOT NULL,
    same_state              boolean        NOT NULL,
    n_items                 integer        NOT NULL,
    actual_kg               numeric(14,4),
    billable_kg             numeric(14,4),
    distance_km             numeric(10,3)  NOT NULL,
    freight_paid            numeric(12,2)  NOT NULL,
    handoff_days            numeric(8,3),
    transit_days            numeric(8,3),
    total_lead_days         numeric(8,3),
    include_in_freight_fit  boolean        NOT NULL,
    include_in_transit_fit  boolean        NOT NULL,
    PRIMARY KEY (order_id, seller_id),
    CHECK (include_in_freight_fit OR include_in_transit_fit),
    CHECK (NOT include_in_freight_fit OR (billable_kg IS NOT NULL AND freight_paid > 0)),
    CHECK (NOT include_in_transit_fit OR (transit_days IS NOT NULL AND handoff_days IS NOT NULL))
);

INSERT INTO mart.shipment_model_frame
SELECT s.order_id,
       s.seller_id,
       s.purchase_date,
       date_trunc('month', s.purchase_date)::date,
       s.is_base_year,
       s.origin_state,
       s.origin_region,
       s.dest_state,
       s.dest_region,
       s.dest_cep3,
       s.same_state,
       s.n_items,
       s.actual_kg,
       s.billable_kg,
       s.distance_km,
       s.freight_paid,
       o.handoff_days,
       o.transit_days,
       o.total_lead_days,
       s.include_in_freight_fit,
       s.include_in_transit_fit
FROM core.fact_shipment s
JOIN core.fact_order o ON o.order_id = s.order_id
WHERE s.include_in_freight_fit OR s.include_in_transit_fit
ORDER BY s.order_id, s.seller_id;
