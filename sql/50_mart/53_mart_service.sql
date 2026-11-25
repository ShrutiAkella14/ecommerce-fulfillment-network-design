-- 53_mart_service.sql
-- Service marts (Phase 5, step 7c). Feed Power BI pages 2-3 and 6.
--   mart.service_monthly_region  BQ11: on-time delivery over time, by customer region
--   mart.seller_dispatch         BQ07: is lateness created by the seller or the carrier?
--   mart.late_vs_review          BQ08: does lateness hurt customers, band by band?
--
-- On time = date(delivered) <= promised date (calendar dates, F7; CN-42).
-- Demand orders = not 'canceled' or 'unavailable' (spec Sec. 9). Months = analysis window.
-- censored_flag (F16): a month is right-censored when an order bought on its last day
-- and taking the P95 lead time would arrive after the data ends. Both the data end
-- (latest delivery) and the P95 come from the data; nothing is typed.
-- seller_dispatch uses single-seller shipments with a measurable dispatch (F3, S09).

DROP TABLE IF EXISTS mart.service_monthly_region CASCADE;

CREATE TABLE mart.service_monthly_region (
    month_start          date          NOT NULL,
    region_code          text          NOT NULL,
    demand_orders        integer       NOT NULL,
    delivered_orders     integer       NOT NULL,
    undelivered_orders   integer       NOT NULL,
    on_time_pct          numeric(8,2),
    median_total_days    numeric(8,3),
    p90_total_days       numeric(8,3),
    mean_days_late       numeric(8,2),
    censored_flag        boolean       NOT NULL,
    PRIMARY KEY (month_start, region_code)
);

WITH months AS (
    SELECT DISTINCT month_start FROM core.dim_date WHERE is_analysis_window
),
areas AS (
    SELECT DISTINCT region_code FROM core.dim_state
),
lim AS (
    SELECT max(delivered_ts)::date AS data_end,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY total_lead_days) AS p95_days
    FROM core.fact_order WHERE include_in_service
),
o AS (
    SELECT date_trunc('month', o.purchase_date)::date AS month_start,
           c.region_code,
           o.*
    FROM core.fact_order o
    JOIN core.dim_customer c ON c.customer_id = o.customer_id
    JOIN core.dim_date d     ON d.date_key    = o.purchase_date
    WHERE d.is_analysis_window
      AND o.has_items
      AND o.order_status NOT IN ('canceled', 'unavailable')
),
agg AS (
    SELECT month_start, region_code,
           count(*)                                   AS demand_orders,
           count(*) FILTER (WHERE include_in_service) AS delivered_orders,
           count(*) FILTER (WHERE NOT is_delivered)   AS undelivered_orders,
           avg((NOT is_late)::int) FILTER (WHERE include_in_service) AS on_time,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY total_lead_days)
               FILTER (WHERE include_in_service)      AS median_total_days,
           percentile_cont(0.9) WITHIN GROUP (ORDER BY total_lead_days)
               FILTER (WHERE include_in_service)      AS p90_total_days,
           avg(days_vs_promise) FILTER (WHERE include_in_service AND is_late) AS mean_days_late
    FROM o
    GROUP BY month_start, region_code
)
INSERT INTO mart.service_monthly_region
SELECT m.month_start, a.region_code,
       coalesce(g.demand_orders, 0),
       coalesce(g.delivered_orders, 0),
       coalesce(g.undelivered_orders, 0),
       round(100 * g.on_time, 2),
       round(g.median_total_days::numeric, 3),
       round(g.p90_total_days::numeric, 3),
       round(g.mean_days_late, 2),
       ((m.month_start + interval '1 month' - interval '1 day')::date
            + ceil(lim.p95_days)::int) > lim.data_end
FROM months m
CROSS JOIN areas a
CROSS JOIN lim
LEFT JOIN agg g ON g.month_start = m.month_start AND g.region_code = a.region_code
ORDER BY m.month_start, a.region_code;

DROP TABLE IF EXISTS mart.seller_dispatch CASCADE;

CREATE TABLE mart.seller_dispatch (
    origin_state                 char(2)       NOT NULL,
    month_start                  date          NOT NULL,
    shipments_measured           integer       NOT NULL CHECK (shipments_measured > 0),
    dispatch_on_time_pct         numeric(8,2)  NOT NULL,
    median_handoff_days          numeric(8,3),
    median_transit_days          numeric(8,3),
    delivered_shipments          integer       NOT NULL,
    late_shipments               integer       NOT NULL,
    late_after_late_dispatch     integer       NOT NULL,
    late_after_on_time_dispatch  integer       NOT NULL,
    PRIMARY KEY (origin_state, month_start),
    CHECK (late_after_late_dispatch + late_after_on_time_dispatch = late_shipments)
);

INSERT INTO mart.seller_dispatch
SELECT s.origin_state,
       date_trunc('month', s.purchase_date)::date,
       count(*),
       round(100 * avg(s.dispatch_on_time::int), 2),
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY o.handoff_days))::numeric, 3),
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY o.transit_days))::numeric, 3),
       count(*) FILTER (WHERE o.include_in_service),
       count(*) FILTER (WHERE o.include_in_service AND o.is_late),
       count(*) FILTER (WHERE o.include_in_service AND o.is_late AND NOT s.dispatch_on_time),
       count(*) FILTER (WHERE o.include_in_service AND o.is_late AND s.dispatch_on_time)
FROM core.fact_shipment s
JOIN core.fact_order o ON o.order_id = s.order_id
WHERE s.is_analysis_window
  AND s.dispatch_on_time IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, 2;

DROP TABLE IF EXISTS mart.late_vs_review CASCADE;

CREATE TABLE mart.late_vs_review (
    band_order       smallint      PRIMARY KEY,
    lateness_band    text          NOT NULL UNIQUE,
    orders           integer       NOT NULL,
    mean_score       numeric(4,2),
    pct_1_2_star     numeric(6,2),
    pct_5_star       numeric(6,2)
);

WITH b AS (
    SELECT * FROM (VALUES
        (1, '10+ days early', -100000, -10),
        (2, '1-9 days early',       -9,  -1),
        (3, 'on promised day',       0,   0),
        (4, '1-3 days late',         1,   3),
        (5, '4-7 days late',         4,   7),
        (6, '8-14 days late',        8,  14),
        (7, '15+ days late',        15, 100000)
    ) AS v (band_order, lateness_band, lo, hi)
),
r AS (
    SELECT o.days_vs_promise, rv.review_score
    FROM core.fact_order o
    JOIN core.fact_review rv ON rv.order_id = o.order_id
    JOIN core.dim_date d     ON d.date_key  = o.purchase_date
    WHERE o.include_in_service AND d.is_analysis_window
)
INSERT INTO mart.late_vs_review
SELECT b.band_order, b.lateness_band,
       count(r.review_score),
       round(avg(r.review_score), 2),
       round(100 * avg((r.review_score <= 2)::int), 2),
       round(100 * avg((r.review_score = 5)::int), 2)
FROM b
LEFT JOIN r ON r.days_vs_promise BETWEEN b.lo AND b.hi
GROUP BY b.band_order, b.lateness_band
ORDER BY b.band_order;
