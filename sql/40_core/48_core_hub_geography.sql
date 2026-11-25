-- 48_core_hub_geography.sql
-- Hub-network geography for the optimization model (Phase 5, step 6g; spec Sec. 12-13).
--
-- All weights are base-year delivered flows (core.fact_shipment.include_in_flows),
-- weighted by actual kg. Coordinates come only from core.dim_geo_zip.
--   core.dim_geo_cep3     destination zones D: state, region, flows, kg-weighted centroid
--   core.origin_gateway   origin states O: kg-weighted seller centroid (linehaul departs here)
--   core.hub_candidate    top customer city by kg in EVERY state (27 rows), located by the
--                         kg-weighted centroid of that city's customer zip points (Sec. 13).
--                         The 0.5% state-share threshold is NOT applied here: Python applies
--                         it from config/parameters.yaml, so the number lives in one place
--                         and the all-27-states check (Sec. 13 step 8) needs no SQL change.
--   core.dist_*           great-circle km (core.fn_haversine_km); circuity is applied in Python
-- A CEP3 that mapped to two states would violate the dim_geo_cep3 primary key (BLOCK).

DROP TABLE IF EXISTS core.dim_geo_cep3 CASCADE;

CREATE TABLE core.dim_geo_cep3 (
    cep3                 char(3)           PRIMARY KEY,
    state                char(2)           NOT NULL REFERENCES core.dim_state (state),
    region_code          text              NOT NULL,
    lat                  double precision  NOT NULL,
    lng                  double precision  NOT NULL,
    base_year_shipments  integer           NOT NULL CHECK (base_year_shipments > 0),
    base_year_kg         numeric(14,4)     NOT NULL CHECK (base_year_kg > 0),
    worst_geo_source     text              NOT NULL
);

INSERT INTO core.dim_geo_cep3
SELECT s.dest_cep3,
       s.dest_state,
       s.dest_region,
       sum(g.lat * s.actual_kg) / sum(s.actual_kg),
       sum(g.lng * s.actual_kg) / sum(s.actual_kg),
       count(*),
       sum(s.actual_kg),
       CASE max(CASE g.geo_source WHEN 'prefix_median' THEN 1
                                  WHEN 'cep3_median'   THEN 2 ELSE 3 END)
            WHEN 1 THEN 'prefix_median' WHEN 2 THEN 'cep3_median' ELSE 'state_median' END
FROM core.fact_shipment s
JOIN core.dim_geo_zip g ON g.zip_prefix = s.dest_zip
WHERE s.include_in_flows
GROUP BY s.dest_cep3, s.dest_state, s.dest_region
ORDER BY s.dest_cep3;

DROP TABLE IF EXISTS core.origin_gateway CASCADE;

CREATE TABLE core.origin_gateway (
    origin_state         char(2)           PRIMARY KEY REFERENCES core.dim_state (state),
    region_code          text              NOT NULL,
    lat                  double precision  NOT NULL,
    lng                  double precision  NOT NULL,
    base_year_shipments  integer           NOT NULL CHECK (base_year_shipments > 0),
    base_year_kg         numeric(14,4)     NOT NULL CHECK (base_year_kg > 0),
    n_sellers            integer           NOT NULL CHECK (n_sellers > 0)
);

INSERT INTO core.origin_gateway
SELECT s.origin_state,
       s.origin_region,
       sum(g.lat * s.actual_kg) / sum(s.actual_kg),
       sum(g.lng * s.actual_kg) / sum(s.actual_kg),
       count(*),
       sum(s.actual_kg),
       count(DISTINCT s.seller_id)
FROM core.fact_shipment s
JOIN core.dim_geo_zip g ON g.zip_prefix = s.origin_zip
WHERE s.include_in_flows
GROUP BY s.origin_state, s.origin_region
ORDER BY s.origin_state;

DROP TABLE IF EXISTS core.hub_candidate CASCADE;

CREATE TABLE core.hub_candidate (
    hub_id                text              PRIMARY KEY,
    city                  text              NOT NULL,
    state                 char(2)           NOT NULL UNIQUE REFERENCES core.dim_state (state),
    region_code           text              NOT NULL,
    lat                   double precision  NOT NULL,
    lng                   double precision  NOT NULL,
    base_year_kg_city     numeric(14,4)     NOT NULL CHECK (base_year_kg_city > 0),
    base_year_kg_state    numeric(14,4)     NOT NULL CHECK (base_year_kg_state >= base_year_kg_city),
    state_kg_share        numeric(8,6)      NOT NULL CHECK (state_kg_share > 0 AND state_kg_share <= 1),
    rule                  text              NOT NULL
);

WITH city AS (
    SELECT s.dest_state                              AS state,
           c.city_raw                                AS city,
           sum(s.actual_kg)                          AS kg,
           sum(g.lat * s.actual_kg) / sum(s.actual_kg) AS lat,
           sum(g.lng * s.actual_kg) / sum(s.actual_kg) AS lng
    FROM core.fact_shipment s
    JOIN stg.customers c     ON c.customer_id = s.customer_id
    JOIN core.dim_geo_zip g  ON g.zip_prefix  = s.dest_zip
    WHERE s.include_in_flows
    GROUP BY s.dest_state, c.city_raw
),
st  AS (SELECT state, sum(kg) AS kg FROM city GROUP BY state),
tot AS (SELECT sum(kg) AS t FROM st),
top AS (SELECT DISTINCT ON (state) state, city, kg, lat, lng
        FROM city ORDER BY state, kg DESC, city)
INSERT INTO core.hub_candidate
SELECT 'H_' || top.state,
       top.city,
       top.state,
       ds.region_code,
       top.lat,
       top.lng,
       top.kg,
       st.kg,
       round(st.kg / tot.t, 6),
       'top customer city by base-year kg in its state'
FROM top
JOIN st ON st.state = top.state
CROSS JOIN tot
JOIN core.dim_state ds ON ds.state = top.state
ORDER BY top.state;

DROP TABLE IF EXISTS core.dist_origin_hub CASCADE;

CREATE TABLE core.dist_origin_hub (
    origin_state  char(2)        NOT NULL REFERENCES core.origin_gateway (origin_state),
    hub_id        text           NOT NULL REFERENCES core.hub_candidate (hub_id),
    gc_km         numeric(10,3)  NOT NULL CHECK (gc_km >= 0),
    PRIMARY KEY (origin_state, hub_id)
);

INSERT INTO core.dist_origin_hub
SELECT o.origin_state, h.hub_id,
       round(core.fn_haversine_km(o.lat, o.lng, h.lat, h.lng)::numeric, 3)
FROM core.origin_gateway o CROSS JOIN core.hub_candidate h
ORDER BY 1, 2;

DROP TABLE IF EXISTS core.dist_hub_cep3 CASCADE;

CREATE TABLE core.dist_hub_cep3 (
    hub_id  text           NOT NULL REFERENCES core.hub_candidate (hub_id),
    cep3    char(3)        NOT NULL REFERENCES core.dim_geo_cep3 (cep3),
    gc_km   numeric(10,3)  NOT NULL CHECK (gc_km >= 0),
    PRIMARY KEY (hub_id, cep3)
);

INSERT INTO core.dist_hub_cep3
SELECT h.hub_id, z.cep3,
       round(core.fn_haversine_km(h.lat, h.lng, z.lat, z.lng)::numeric, 3)
FROM core.hub_candidate h CROSS JOIN core.dim_geo_cep3 z
ORDER BY 1, 2;

DROP TABLE IF EXISTS core.dist_origin_cep3 CASCADE;

CREATE TABLE core.dist_origin_cep3 (
    origin_state  char(2)        NOT NULL REFERENCES core.origin_gateway (origin_state),
    cep3          char(3)        NOT NULL REFERENCES core.dim_geo_cep3 (cep3),
    gc_km         numeric(10,3)  NOT NULL CHECK (gc_km >= 0),
    PRIMARY KEY (origin_state, cep3)
);

INSERT INTO core.dist_origin_cep3
SELECT o.origin_state, z.cep3,
       round(core.fn_haversine_km(o.lat, o.lng, z.lat, z.lng)::numeric, 3)
FROM core.origin_gateway o CROSS JOIN core.dim_geo_cep3 z
ORDER BY 1, 2;
