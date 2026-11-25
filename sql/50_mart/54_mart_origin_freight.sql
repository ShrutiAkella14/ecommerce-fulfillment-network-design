-- 54_mart_origin_freight.sql
-- Supply concentration and freight shape (Phase 5, step 7d). Feeds Power BI page 3
-- and the freight-model design (spec Sec. 10).
--   mart.origin_concentration  BQ04: how concentrated is supply? Two levels:
--                              'state' and 'seller'; kg share, cumulative share,
--                              rank, and a decile (NTILE) for sellers.
--                              Population: base-year flows (include_in_flows).
--   mart.freight_band          BQ09: how does freight scale with distance AND weight?
--                              Distance band x billable-weight band. Population: base-year
--                              shipments in the freight-fit set (freight > 0, observed kg,
--                              geo_ok). Extends the spec's distance x same-state grain to
--                              distance x weight (CN-49), because per-kg cost depends on
--                              parcel weight; same-state share is kept as a column.
-- Bands are explicit (Brazilian distances are skewed); weight bands use billable kg,
-- which is what carriers price.

DROP TABLE IF EXISTS mart.origin_concentration CASCADE;

CREATE TABLE mart.origin_concentration (
    level            text           NOT NULL CHECK (level IN ('state', 'seller')),
    origin_key       text           NOT NULL,
    origin_state     char(2)        NOT NULL,
    shipments        integer        NOT NULL,
    kg               numeric(14,4)  NOT NULL,
    kg_share_pct     numeric(8,4)   NOT NULL,
    cum_kg_share_pct numeric(8,4)   NOT NULL,
    kg_rank          integer        NOT NULL,
    kg_decile        smallint,
    PRIMARY KEY (level, origin_key)
);

WITH f AS (
    SELECT origin_state, seller_id, actual_kg
    FROM core.fact_shipment WHERE include_in_flows
),
st AS (
    SELECT 'state'::text AS level, origin_state AS origin_key, origin_state,
           count(*) AS shipments, sum(actual_kg) AS kg
    FROM f GROUP BY origin_state
),
se AS (
    SELECT 'seller'::text AS level, seller_id AS origin_key, min(origin_state) AS origin_state,
           count(*) AS shipments, sum(actual_kg) AS kg
    FROM f GROUP BY seller_id
),
u AS (
    SELECT * FROM st UNION ALL SELECT * FROM se
)
INSERT INTO mart.origin_concentration
SELECT level, origin_key, origin_state, shipments, kg,
       round(100 * kg / sum(kg) OVER (PARTITION BY level), 4),
       round(100 * sum(kg) OVER (PARTITION BY level ORDER BY kg DESC, origin_key
                                 ROWS UNBOUNDED PRECEDING)
                 / sum(kg) OVER (PARTITION BY level), 4),
       rank() OVER (PARTITION BY level ORDER BY kg DESC),
       CASE WHEN level = 'seller'
            THEN ntile(10) OVER (PARTITION BY level ORDER BY kg DESC, origin_key) END
FROM u
ORDER BY level, kg DESC, origin_key;

DROP TABLE IF EXISTS mart.freight_band CASCADE;

CREATE TABLE mart.freight_band (
    distance_band_order   smallint       NOT NULL,
    distance_band         text           NOT NULL,
    weight_band_order     smallint       NOT NULL,
    weight_band           text           NOT NULL,
    shipments             integer        NOT NULL CHECK (shipments > 0),
    same_state_pct        numeric(6,2)   NOT NULL,
    median_km             numeric(10,3)  NOT NULL,
    median_billable_kg    numeric(10,4)  NOT NULL,
    median_freight        numeric(10,2)  NOT NULL,
    mean_freight          numeric(10,2)  NOT NULL,
    freight_per_billable_kg numeric(10,4) NOT NULL,
    PRIMARY KEY (distance_band_order, weight_band_order)
);

WITH db AS (
    SELECT * FROM (VALUES
        (1, '0-100 km',        0,    100),
        (2, '100-250 km',    100,    250),
        (3, '250-500 km',    250,    500),
        (4, '500-1000 km',   500,   1000),
        (5, '1000-1500 km', 1000,   1500),
        (6, '1500-2000 km', 1500,   2000),
        (7, '2000-3000 km', 2000,   3000),
        (8, '3000+ km',     3000, 100000)
    ) AS v (band_order, band, lo, hi)
),
wb AS (
    SELECT * FROM (VALUES
        (1, '<0.5 kg',    0,    0.5),
        (2, '0.5-1 kg',   0.5,  1),
        (3, '1-2 kg',     1,    2),
        (4, '2-5 kg',     2,    5),
        (5, '5-10 kg',    5,    10),
        (6, '10+ kg',     10,   100000)
    ) AS v (band_order, band, lo, hi)
),
s AS (
    SELECT distance_km, billable_kg, freight_paid, same_state
    FROM core.fact_shipment
    WHERE include_in_freight_fit AND is_base_year
)
INSERT INTO mart.freight_band
SELECT db.band_order, db.band, wb.band_order, wb.band,
       count(*),
       round(100 * avg(s.same_state::int), 2),
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY s.distance_km))::numeric, 3),
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY s.billable_kg))::numeric, 4),
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY s.freight_paid))::numeric, 2),
       round(avg(s.freight_paid), 2),
       round(sum(s.freight_paid) / sum(s.billable_kg), 4)
FROM s
JOIN db ON s.distance_km >= db.lo AND s.distance_km < db.hi
JOIN wb ON s.billable_kg >= wb.lo AND s.billable_kg < wb.hi
GROUP BY db.band_order, db.band, wb.band_order, wb.band
ORDER BY db.band_order, wb.band_order;
