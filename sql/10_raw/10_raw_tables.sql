-- 10_raw_tables.sql
-- Raw layer: one table per Olist CSV, columns in source order and source spelling, every column TEXT.
-- Nothing is typed, trimmed or cleaned here; that happens in stg.
-- Lineage columns: _source_file (CSV name), _row_num (1 = first data line after the header),
-- _loaded_at (load time). Full reload: each run drops and recreates the tables.

DROP TABLE IF EXISTS raw.olist_customers CASCADE;
CREATE TABLE raw.olist_customers (
    customer_id               text,
    customer_unique_id        text,
    customer_zip_code_prefix  text,
    customer_city             text,
    customer_state            text,
    _source_file  text        NOT NULL DEFAULT 'olist_customers_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_geolocation CASCADE;
CREATE TABLE raw.olist_geolocation (
    geolocation_zip_code_prefix  text,
    geolocation_lat              text,
    geolocation_lng              text,
    geolocation_city             text,
    geolocation_state            text,
    _source_file  text        NOT NULL DEFAULT 'olist_geolocation_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_orders CASCADE;
CREATE TABLE raw.olist_orders (
    order_id                       text,
    customer_id                    text,
    order_status                   text,
    order_purchase_timestamp       text,
    order_approved_at              text,
    order_delivered_carrier_date   text,
    order_delivered_customer_date  text,
    order_estimated_delivery_date  text,
    _source_file  text        NOT NULL DEFAULT 'olist_orders_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_order_items CASCADE;
CREATE TABLE raw.olist_order_items (
    order_id             text,
    order_item_id        text,
    product_id           text,
    seller_id            text,
    shipping_limit_date  text,
    price                text,
    freight_value        text,
    _source_file  text        NOT NULL DEFAULT 'olist_order_items_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_order_payments CASCADE;
CREATE TABLE raw.olist_order_payments (
    order_id              text,
    payment_sequential    text,
    payment_type          text,
    payment_installments  text,
    payment_value         text,
    _source_file  text        NOT NULL DEFAULT 'olist_order_payments_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_order_reviews CASCADE;
CREATE TABLE raw.olist_order_reviews (
    review_id                text,
    order_id                 text,
    review_score             text,
    review_comment_title     text,
    review_comment_message   text,
    review_creation_date     text,
    review_answer_timestamp  text,
    _source_file  text        NOT NULL DEFAULT 'olist_order_reviews_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_products CASCADE;
CREATE TABLE raw.olist_products (
    product_id                  text,
    product_category_name       text,
    product_name_lenght         text,
    product_description_lenght  text,
    product_photos_qty          text,
    product_weight_g            text,
    product_length_cm           text,
    product_height_cm           text,
    product_width_cm            text,
    _source_file  text        NOT NULL DEFAULT 'olist_products_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.olist_sellers CASCADE;
CREATE TABLE raw.olist_sellers (
    seller_id               text,
    seller_zip_code_prefix  text,
    seller_city             text,
    seller_state            text,
    _source_file  text        NOT NULL DEFAULT 'olist_sellers_dataset.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.product_category_name_translation CASCADE;
CREATE TABLE raw.product_category_name_translation (
    product_category_name          text,
    product_category_name_english  text,
    _source_file  text        NOT NULL DEFAULT 'product_category_name_translation.csv',
    _row_num      bigint      GENERATED ALWAYS AS IDENTITY,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE raw.olist_customers IS 'Source: olist_customers_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_geolocation IS 'Source: olist_geolocation_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_orders IS 'Source: olist_orders_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_order_items IS 'Source: olist_order_items_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_order_payments IS 'Source: olist_order_payments_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_order_reviews IS 'Source: olist_order_reviews_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.olist_products IS 'Source: olist_products_dataset.csv (Kaggle olistbr/brazilian-ecommerce); column names keep the source spelling';
COMMENT ON TABLE raw.olist_sellers IS 'Source: olist_sellers_dataset.csv (Kaggle olistbr/brazilian-ecommerce)';
COMMENT ON TABLE raw.product_category_name_translation IS 'Source: product_category_name_translation.csv (Kaggle olistbr/brazilian-ecommerce)';
