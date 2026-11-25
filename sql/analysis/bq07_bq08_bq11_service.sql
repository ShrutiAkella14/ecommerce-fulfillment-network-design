-- bq07_bq08_bq11_service.sql
-- BQ07  Is lateness created at seller dispatch or in carrier transit?
-- BQ08  Does lateness hurt customers?
-- BQ11  How has service evolved by month and region?
-- Read-only. Analysis window (Jan 2017 - Aug 2018). On time = delivered on or before
-- the promised date (calendar dates).
-- Run: psql -h localhost -U hubnet -d olist_network -f sql/analysis/bq07_bq08_bq11_service.sql
-- Techniques: lead-time decomposition, weighted averages, CASE bands, HAVING guards.

\echo '== BQ07a  Late shipments: seller dispatch vs carrier transit (national) =='
SELECT sum(shipments_measured) AS measured,
       round(sum(dispatch_on_time_pct * shipments_measured) / sum(shipments_measured), 2)
                                             AS dispatch_on_time_pct,
       sum(late_shipments)                   AS late,
       sum(late_after_late_dispatch)         AS late_seller_dispatch,
       sum(late_after_on_time_dispatch)      AS late_carrier_transit,
       round(100.0 * sum(late_after_on_time_dispatch) / nullif(sum(late_shipments), 0), 1)
                                             AS pct_late_from_carrier
FROM bi.v_dispatch_compliance;

\echo '== BQ07b  By origin state (at least 1,000 measured shipments) =='
SELECT origin_state,
       sum(shipments_measured) AS measured,
       round(sum(dispatch_on_time_pct * shipments_measured) / sum(shipments_measured), 2)
                               AS dispatch_on_time_pct,
       sum(late_shipments)     AS late,
       round(100.0 * sum(late_after_on_time_dispatch) / nullif(sum(late_shipments), 0), 1)
                               AS pct_late_from_carrier
FROM bi.v_dispatch_compliance
GROUP BY origin_state
HAVING sum(shipments_measured) >= 1000
ORDER BY measured DESC;

\echo '== BQ08  Review score by lateness band =='
SELECT lateness_band, orders, mean_score, pct_1_2_star, pct_5_star
FROM bi.v_late_vs_review
ORDER BY band_order;

\echo '== BQ11a  National on-time rate by month =='
SELECT month_start,
       sum(delivered_orders) AS delivered,
       round(sum(on_time_pct * delivered_orders) / nullif(sum(delivered_orders), 0), 2) AS on_time_pct,
       sum(undelivered_orders) AS undelivered,
       bool_or(censored_flag)  AS censored
FROM bi.v_service_monthly
GROUP BY month_start
ORDER BY month_start;

\echo '== BQ11b  Ten worst region-months (at least 200 delivered orders) =='
SELECT month_start, region_code, delivered_orders, on_time_pct,
       median_total_days, mean_days_late
FROM bi.v_service_monthly
WHERE delivered_orders >= 200
ORDER BY on_time_pct
LIMIT 10;
