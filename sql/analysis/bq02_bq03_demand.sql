-- bq02_bq03_demand.sql
-- BQ02: Where is demand, and how fast is it growing?
-- BQ03: How concentrated is destination demand (state, CEP3 zone)?
-- Read-only. Demand = shipments of orders not canceled/unavailable, analysis window.
-- Run: psql -h localhost -U hubnet -d olist_network -f sql/analysis/bq02_bq03_demand.sql
-- Techniques: GROUP BY, LAG window, RANK, running SUM() OVER for cumulative share.

\echo '== BQ02a  National demand by month, with month-over-month change =='
WITH nat AS (
    SELECT month_start, sum(shipments) AS shipments, sum(orders) AS orders,
           sum(kg) AS kg
    FROM bi.v_demand_monthly
    GROUP BY month_start
)
SELECT month_start, shipments, orders,
       round(kg / 1000, 1) AS tonnes,
       round(100.0 * (shipments - lag(shipments) OVER (ORDER BY month_start))
             / nullif(lag(shipments) OVER (ORDER BY month_start), 0), 1) AS mom_pct,
       round(kg / nullif(shipments, 0), 2) AS kg_per_shipment
FROM nat
ORDER BY month_start;

\echo '== BQ02b  Latest month by region: level, share, MoM and YoY =='
WITH reg AS (
    SELECT month_start, region_code, sum(shipments) AS shipments
    FROM bi.v_demand_monthly
    GROUP BY month_start, region_code
),
g AS (
    SELECT month_start, region_code, shipments,
           lag(shipments)     OVER w AS prev_month,
           lag(shipments, 12) OVER w AS prev_year
    FROM reg
    WINDOW w AS (PARTITION BY region_code ORDER BY month_start)
)
SELECT month_start, region_code, shipments,
       round(100.0 * shipments / nullif(sum(shipments) OVER (), 0), 1)  AS share_pct,
       round(100.0 * (shipments - prev_month) / nullif(prev_month, 0), 1) AS mom_pct,
       round(100.0 * (shipments - prev_year)  / nullif(prev_year, 0), 1)  AS yoy_pct
FROM g
WHERE month_start = (SELECT max(month_start) FROM reg)
ORDER BY shipments DESC;

\echo '== BQ03a  Destination states ranked by base-year kg (Pareto) =='
WITH st AS (
    SELECT dest_state, sum(actual_kg) AS kg, sum(shipments) AS shipments
    FROM mart.od_flow_base_year
    GROUP BY dest_state
)
SELECT rank() OVER (ORDER BY kg DESC) AS rk, dest_state, shipments,
       round(kg / 1000, 2) AS tonnes,
       round(100 * kg / sum(kg) OVER (), 2) AS share_pct,
       round(100 * sum(kg) OVER (ORDER BY kg DESC, dest_state ROWS UNBOUNDED PRECEDING)
                 / sum(kg) OVER (), 2) AS cum_share_pct
FROM st
ORDER BY kg DESC;

\echo '== BQ03b  How many CEP3 zones hold 50% and 80% of base-year kg? =='
WITH z AS (
    SELECT dest_cep3, sum(actual_kg) AS kg
    FROM mart.od_flow_base_year
    GROUP BY dest_cep3
),
c AS (
    SELECT row_number() OVER (ORDER BY kg DESC, dest_cep3) AS n,
           100 * sum(kg) OVER (ORDER BY kg DESC, dest_cep3 ROWS UNBOUNDED PRECEDING)
               / sum(kg) OVER () AS cum_pct
    FROM z
)
SELECT count(*)                          AS zones,
       min(n) FILTER (WHERE cum_pct >= 50) AS zones_for_50pct,
       min(n) FILTER (WHERE cum_pct >= 80) AS zones_for_80pct
FROM c;
