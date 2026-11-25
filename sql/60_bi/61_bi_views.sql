-- 61_bi_views.sql
-- The bi layer: the ONLY objects Power BI reads (spec Sec. 4-5, 17). Phase 5, step 7g.
-- Each view is a stable contract over a mart or core dimension, so a mart can change
-- without breaking the dashboard. This is the skeleton: views whose data exists now.
-- Forecast, model, scenario and assumption views are added in Phases 6-11.
-- Audit-log views (bi.v_dq_*) live in sql/90_dq/98_dq_bi_views.sql, because the dq
-- tables are created in 90_dq, after this layer runs.

DROP VIEW IF EXISTS bi.v_dim_state CASCADE;
CREATE VIEW bi.v_dim_state AS
SELECT state, state_name, region_code, region_name
FROM core.dim_state;

DROP VIEW IF EXISTS bi.v_dim_month CASCADE;
CREATE VIEW bi.v_dim_month AS
SELECT month_start,
       min(month_label)         AS month_label,
       min(year)                AS year,
       min(month)               AS month,
       bool_or(is_analysis_window) AS is_analysis_window,
       bool_or(is_base_year)       AS is_base_year,
       bool_or(is_design_year)     AS is_design_year
FROM core.dim_date
GROUP BY month_start;

DROP VIEW IF EXISTS bi.v_dim_hub CASCADE;
CREATE VIEW bi.v_dim_hub AS
SELECT hub_id, city, state, region_code, lat, lng,
       base_year_kg_city, base_year_kg_state, state_kg_share
FROM core.hub_candidate;

DROP VIEW IF EXISTS bi.v_demand_monthly CASCADE;
CREATE VIEW bi.v_demand_monthly AS
SELECT month_start, state, region_code, shipments, orders, items, kg,
       item_value, freight_paid, shipments_mom_pct, shipments_yoy_pct
FROM mart.demand_monthly_state;

DROP VIEW IF EXISTS bi.v_lane_performance CASCADE;
CREATE VIEW bi.v_lane_performance AS
SELECT origin_state, dest_state, origin_state || '>' || dest_state AS lane,
       origin_region, dest_region, same_state,
       shipments, kg, billable_kg, item_value, freight_paid,
       round(kg / shipments, 4) AS avg_kg_per_shipment,
       freight_per_kg, freight_pct_value,
       spend_rank, spend_share_pct, cum_spend_share_pct, median_km,
       timed_shipments, median_total_days, p90_total_days,
       median_transit_days, p90_transit_days, late_rate_pct, mean_days_late
FROM mart.lane_state_base_year;

DROP VIEW IF EXISTS bi.v_lane_exceptions CASCADE;
CREATE VIEW bi.v_lane_exceptions AS
SELECT origin_state || '>' || dest_state AS lane, *
FROM mart.lane_exceptions;

DROP VIEW IF EXISTS bi.v_freight_band CASCADE;
CREATE VIEW bi.v_freight_band AS
SELECT * FROM mart.freight_band;

DROP VIEW IF EXISTS bi.v_service_monthly CASCADE;
CREATE VIEW bi.v_service_monthly AS
SELECT * FROM mart.service_monthly_region;

DROP VIEW IF EXISTS bi.v_dispatch_compliance CASCADE;
CREATE VIEW bi.v_dispatch_compliance AS
SELECT * FROM mart.seller_dispatch;

DROP VIEW IF EXISTS bi.v_late_vs_review CASCADE;
CREATE VIEW bi.v_late_vs_review AS
SELECT * FROM mart.late_vs_review;

DROP VIEW IF EXISTS bi.v_origin_concentration CASCADE;
CREATE VIEW bi.v_origin_concentration AS
SELECT * FROM mart.origin_concentration;
