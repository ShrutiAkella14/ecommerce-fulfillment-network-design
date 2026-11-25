-- 22_stg_customers_sellers.sql
-- Typed customers and sellers. Constraints act as BLOCK checks: if one fails, `hubnet build-sql` rolls back.
-- S01 (unique keys) via PRIMARY KEY; S05 (5-digit zip prefix) via CHECK.
-- Sellers keep their declared state as stated_state; the origin state used in analysis comes from core.dim_geo_zip (D4).

DROP TABLE IF EXISTS stg.customers CASCADE;
CREATE TABLE stg.customers (
    customer_id         text    PRIMARY KEY,
    customer_unique_id  text    NOT NULL,
    zip_prefix          char(5) NOT NULL CHECK (zip_prefix ~ '^[0-9]{5}$'),
    city_raw            text,
    state               char(2) NOT NULL,
    source_row          bigint  NOT NULL
);
INSERT INTO stg.customers (customer_id, customer_unique_id, zip_prefix, city_raw, state, source_row)
SELECT customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state, _row_num
FROM raw.olist_customers;

DROP TABLE IF EXISTS stg.sellers CASCADE;
CREATE TABLE stg.sellers (
    seller_id     text    PRIMARY KEY,
    zip_prefix    char(5) NOT NULL CHECK (zip_prefix ~ '^[0-9]{5}$'),
    city_raw      text,
    stated_state  char(2) NOT NULL,
    source_row    bigint  NOT NULL
);
INSERT INTO stg.sellers (seller_id, zip_prefix, city_raw, stated_state, source_row)
SELECT seller_id, seller_zip_code_prefix, seller_city, seller_state, _row_num
FROM raw.olist_sellers;

COMMENT ON TABLE stg.customers IS 'Typed Olist customers (one row per order-level customer_id); PK = S01, zip CHECK = S05';
COMMENT ON TABLE stg.sellers IS 'Typed Olist sellers; stated_state is the declared state, analysis uses core.dim_geo_zip.state (D4)';
