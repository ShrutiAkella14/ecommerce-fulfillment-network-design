-- 52_mart_lane.sql
-- Lane performance, seller state -> customer state, base year (Phase 5, step 7b).
-- Answers BQ05 (costliest lanes, total and per kg), BQ06 (slow or late lanes)
-- and BQ10 (lanes that are both expensive and late). Feeds Power BI page 3.
--
-- Population: base-year delivered shipments (core.fact_shipment).
--   freight_per_kg  = freight of shipments with known kg / their actual kg
--   spend_rank, cumulative spend share: the Pareto view of freight spend
--   service metrics use single-seller shipments only (F3: multi-seller orders have
--   order-level timestamps); transit uses the lead-time decomposition set.
-- mart.lane_exceptions: lanes with >= 30 shipments whose freight per kg is at or above
-- the P90 of such lanes (spec Sec. 5) AND whose late rate is at or above their P75
-- (the late threshold is an assumption; the spec leaves it open). Thresholds are
-- shown as columns.

DROP VIEW IF EXISTS mart.lane_exceptions CASCADE;
DROP TABLE IF EXISTS mart.lane_state_base_year CASCADE;

CREATE TABLE mart.lane_state_base_year (
    origin_state          char(2)        NOT NULL,
    dest_state            char(2)        NOT NULL,
    origin_region         text           NOT NULL,
    dest_region           text           NOT NULL,
    same_state            boolean        NOT NULL,
    shipments             integer        NOT NULL CHECK (shipments > 0),
    kg                    numeric(14,4)  NOT NULL,
    billable_kg           numeric(14,4)  NOT NULL,
    item_value            numeric(14,2)  NOT NULL,
    freight_paid          numeric(14,2)  NOT NULL,
    freight_per_kg        numeric(10,4),
    freight_pct_value     numeric(8,2),
    spend_rank            integer        NOT NULL,
    spend_share_pct       numeric(8,4)   NOT NULL,
    cum_spend_share_pct   numeric(8,4)   NOT NULL,
    median_km             numeric(10,3)  NOT NULL,
    timed_shipments       integer        NOT NULL,
    median_total_days     numeric(8,3),
    p90_total_days        numeric(8,3),
    median_transit_days   numeric(8,3),
    p90_transit_days      numeric(8,3),
    late_rate_pct         numeric(8,2),
    mean_days_late        numeric(8,2),
    PRIMARY KEY (origin_state, dest_state)
);

WITH s AS (
    SELECT s.*, o.is_multi_seller, o.include_in_service, o.include_in_decomposition,
           o.total_lead_days, o.transit_days, o.is_late, o.days_vs_promise
    FROM core.fact_shipment s
    JOIN core.fact_order o ON o.order_id = s.order_id
    WHERE s.is_delivered AND s.is_base_year
),
lane AS (
    SELECT origin_state, dest_state, origin_region, dest_region, same_state,
           count(*)                                              AS shipments,
           coalesce(sum(actual_kg), 0)                           AS kg,
           coalesce(sum(billable_kg), 0)                         AS billable_kg,
           sum(item_value)                                       AS item_value,
           sum(freight_paid)                                     AS freight_paid,
           sum(freight_paid) FILTER (WHERE actual_kg IS NOT NULL) AS freight_kg_known,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY distance_km) AS median_km,
           count(*) FILTER (WHERE NOT is_multi_seller AND include_in_service) AS timed_shipments,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY total_lead_days)
               FILTER (WHERE NOT is_multi_seller AND include_in_service)    AS median_total_days,
           percentile_cont(0.9) WITHIN GROUP (ORDER BY total_lead_days)
               FILTER (WHERE NOT is_multi_seller AND include_in_service)    AS p90_total_days,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY transit_days)
               FILTER (WHERE include_in_decomposition)                      AS median_transit_days,
           percentile_cont(0.9) WITHIN GROUP (ORDER BY transit_days)
               FILTER (WHERE include_in_decomposition)                      AS p90_transit_days,
           avg(is_late::int)       FILTER (WHERE NOT is_multi_seller AND include_in_service) AS late_rate,
           avg(days_vs_promise)    FILTER (WHERE NOT is_multi_seller AND include_in_service
                                           AND is_late)                    AS mean_days_late
    FROM s
    GROUP BY origin_state, dest_state, origin_region, dest_region, same_state
)
INSERT INTO mart.lane_state_base_year
SELECT origin_state, dest_state, origin_region, dest_region, same_state,
       shipments, kg, billable_kg, item_value, freight_paid,
       round(freight_kg_known / nullif(kg, 0), 4),
       round(100 * freight_paid / nullif(item_value, 0), 2),
       rank() OVER (ORDER BY freight_paid DESC),
       round(100 * freight_paid / sum(freight_paid) OVER (), 4),
       round(100 * sum(freight_paid) OVER (ORDER BY freight_paid DESC, origin_state, dest_state
                                            ROWS UNBOUNDED PRECEDING)
                 / sum(freight_paid) OVER (), 4),
       round(median_km::numeric, 3),
       timed_shipments,
       round(median_total_days::numeric, 3),
       round(p90_total_days::numeric, 3),
       round(median_transit_days::numeric, 3),
       round(p90_transit_days::numeric, 3),
       round(100 * late_rate, 2),
       round(mean_days_late, 2)
FROM lane
ORDER BY origin_state, dest_state;

CREATE VIEW mart.lane_exceptions AS
WITH guarded AS (
    SELECT * FROM mart.lane_state_base_year
    WHERE shipments >= 30 AND freight_per_kg IS NOT NULL AND late_rate_pct IS NOT NULL
),
t AS (
    SELECT percentile_cont(0.9) WITHIN GROUP (ORDER BY freight_per_kg) AS p90_freight_per_kg,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY late_rate_pct) AS p75_late_rate_pct
    FROM guarded
)
SELECT g.origin_state, g.dest_state, g.dest_region, g.shipments,
       g.freight_per_kg, round(t.p90_freight_per_kg::numeric, 4) AS p90_freight_per_kg,
       g.late_rate_pct,  round(t.p75_late_rate_pct::numeric, 2)  AS p75_late_rate_pct,
       g.median_km, g.median_total_days, g.freight_paid
FROM guarded g CROSS JOIN t
WHERE g.freight_per_kg >= t.p90_freight_per_kg
  AND g.late_rate_pct  >= t.p75_late_rate_pct
ORDER BY g.freight_paid DESC;
