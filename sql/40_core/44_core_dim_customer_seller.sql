-- 44_core_dim_customer_seller.sql
-- Core customer and seller dimensions (Phase 5, step 6c).
--
-- Each row carries the 5-digit zip prefix (link to coordinates), CEP3 (the
-- destination zone the hub model routes to), state and IBGE macro-region.
-- Coordinates live only in core.dim_geo_zip; these tables point to it and never
-- copy lat/lng. Region follows the state the customer or seller stated (OBS);
-- the geolocation file's own state is a quality flag there, not the business answer.
-- Foreign keys make an unknown zip prefix or state fail the build (BLOCK).

DROP TABLE IF EXISTS core.dim_customer CASCADE;

CREATE TABLE core.dim_customer (
    customer_id  text     PRIMARY KEY,
    zip_prefix   char(5)  NOT NULL REFERENCES core.dim_geo_zip (zip_prefix),
    cep3         char(3)  NOT NULL,
    state        char(2)  NOT NULL REFERENCES core.dim_state (state),
    region_code  text     NOT NULL,
    CHECK (cep3 = left(zip_prefix, 3))
);

INSERT INTO core.dim_customer (customer_id, zip_prefix, cep3, state, region_code)
SELECT c.customer_id,
       c.zip_prefix,
       left(c.zip_prefix, 3),
       c.state,
       s.region_code
FROM stg.customers c
JOIN core.dim_state s ON s.state = c.state
ORDER BY c.customer_id;

CREATE INDEX ON core.dim_customer (cep3);

DROP TABLE IF EXISTS core.dim_seller CASCADE;

CREATE TABLE core.dim_seller (
    seller_id    text     PRIMARY KEY,
    zip_prefix   char(5)  NOT NULL REFERENCES core.dim_geo_zip (zip_prefix),
    cep3         char(3)  NOT NULL,
    state        char(2)  NOT NULL REFERENCES core.dim_state (state),
    region_code  text     NOT NULL,
    CHECK (cep3 = left(zip_prefix, 3))
);

INSERT INTO core.dim_seller (seller_id, zip_prefix, cep3, state, region_code)
SELECT x.seller_id,
       x.zip_prefix,
       left(x.zip_prefix, 3),
       x.stated_state,
       s.region_code
FROM stg.sellers x
JOIN core.dim_state s ON s.state = x.stated_state
ORDER BY x.seller_id;

CREATE INDEX ON core.dim_seller (state);
