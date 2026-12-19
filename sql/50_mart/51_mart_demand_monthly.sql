-- 51_mart_demand_monthly.sql
-- Demand by purchase month and destination (Phase 5, step 7a).
-- Answers BQ02 (where is demand and how fast is it growing?) and feeds BQ03
-- (concentration), Power BI page 2 and the forecast (spec Sec. 9).
--
-- Demand = shipments of orders not 'canceled' or 'unavailable' (spec Sec. 9);
-- shipped-but-undelivered orders count. Months = the analysis window in
-- core.dim_date (Jan 2017 - Jul 2018), so no date is typed here.
-- The month x area grid is complete (zero-filled), so LAG compares each month
-- with the true previous month. YoY needs 12 prior months, so it starts Jan 2018;
-- earlier rows are blank, never estimated.

DROP TABLE IF EXISTS mart.demand_monthly_region CASCADE;

CREATE TABLE mart.demand_monthly_region (
    month_start        date           NOT NULL,
    region_code        text           NOT NULL,
    shipments          integer        NOT NULL,
    orders             integer        NOT NULL,
    items              integer        NOT NULL,
    kg                 numeric(14,4)  NOT NULL,
    item_value         numeric(14,2)  NOT NULL,
    freight_paid       numeric(14,2)  NOT NULL,
    shipments_mom_pct  numeric(8,2),
    shipments_yoy_pct  numeric(8,2),
    PRIMARY KEY (month_start, region_code)
);

WITH months AS (
    SELECT DISTINCT month_start FROM core.dim_date WHERE is_analysis_window
),
areas AS (
    SELECT DISTINCT region_code FROM core.dim_state
),
d AS (
    SELECT date_trunc('month', s.purchase_date)::date AS month_start,
           s.dest_region                              AS region_code,
           count(*)                                   AS shipments,
           count(DISTINCT s.order_id)                 AS orders,
           sum(s.n_items)                             AS items,
           coalesce(sum(s.actual_kg), 0)              AS kg,
           sum(s.item_value)                          AS item_value,
           sum(s.freight_paid)                        AS freight_paid
    FROM core.fact_shipment s
    JOIN core.fact_order o ON o.order_id = s.order_id
    WHERE s.is_analysis_window
      AND o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY 1, 2
),
g AS (
    SELECT m.month_start, a.region_code,
           coalesce(d.shipments, 0)    AS shipments,
           coalesce(d.orders, 0)       AS orders,
           coalesce(d.items, 0)        AS items,
           coalesce(d.kg, 0)           AS kg,
           coalesce(d.item_value, 0)   AS item_value,
           coalesce(d.freight_paid, 0) AS freight_paid
    FROM months m
    CROSS JOIN areas a
    LEFT JOIN d ON d.month_start = m.month_start AND d.region_code = a.region_code
)
INSERT INTO mart.demand_monthly_region
SELECT month_start, region_code, shipments, orders, items, kg, item_value, freight_paid,
       round(100.0 * (shipments - lag(shipments) OVER w)
             / nullif(lag(shipments) OVER w, 0), 2),
       round(100.0 * (shipments - lag(shipments, 12) OVER w)
             / nullif(lag(shipments, 12) OVER w, 0), 2)
FROM g
WINDOW w AS (PARTITION BY region_code ORDER BY month_start)
ORDER BY month_start, region_code;

DROP TABLE IF EXISTS mart.demand_monthly_state CASCADE;

CREATE TABLE mart.demand_monthly_state (
    month_start        date           NOT NULL,
    state              char(2)        NOT NULL,
    region_code        text           NOT NULL,
    shipments          integer        NOT NULL,
    orders             integer        NOT NULL,
    items              integer        NOT NULL,
    kg                 numeric(14,4)  NOT NULL,
    item_value         numeric(14,2)  NOT NULL,
    freight_paid       numeric(14,2)  NOT NULL,
    shipments_mom_pct  numeric(8,2),
    shipments_yoy_pct  numeric(8,2),
    PRIMARY KEY (month_start, state)
);

WITH months AS (
    SELECT DISTINCT month_start FROM core.dim_date WHERE is_analysis_window
),
d AS (
    SELECT date_trunc('month', s.purchase_date)::date AS month_start,
           s.dest_state                               AS state,
           count(*)                                   AS shipments,
           count(DISTINCT s.order_id)                 AS orders,
           sum(s.n_items)                             AS items,
           coalesce(sum(s.actual_kg), 0)              AS kg,
           sum(s.item_value)                          AS item_value,
           sum(s.freight_paid)                        AS freight_paid
    FROM core.fact_shipment s
    JOIN core.fact_order o ON o.order_id = s.order_id
    WHERE s.is_analysis_window
      AND o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY 1, 2
),
g AS (
    SELECT m.month_start, st.state, st.region_code,
           coalesce(d.shipments, 0)    AS shipments,
           coalesce(d.orders, 0)       AS orders,
           coalesce(d.items, 0)        AS items,
           coalesce(d.kg, 0)           AS kg,
           coalesce(d.item_value, 0)   AS item_value,
           coalesce(d.freight_paid, 0) AS freight_paid
    FROM months m
    CROSS JOIN core.dim_state st
    LEFT JOIN d ON d.month_start = m.month_start AND d.state = st.state
)
INSERT INTO mart.demand_monthly_state
SELECT month_start, state, region_code, shipments, orders, items, kg, item_value, freight_paid,
       round(100.0 * (shipments - lag(shipments) OVER w)
             / nullif(lag(shipments) OVER w, 0), 2),
       round(100.0 * (shipments - lag(shipments, 12) OVER w)
             / nullif(lag(shipments, 12) OVER w, 0), 2)
FROM g
WINDOW w AS (PARTITION BY state ORDER BY month_start)
ORDER BY month_start, state;
