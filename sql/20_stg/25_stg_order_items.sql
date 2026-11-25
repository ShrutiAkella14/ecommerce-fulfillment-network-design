-- 25_stg_order_items.sql
-- Typed order items. PK (order_id, order_item_id) = S01; FKs to orders, products, sellers = S03.
-- price > 0 and freight_value >= 0 are BLOCK rules; zero freight is a FLAG (S10).
-- freight_value is the freight the CUSTOMER PAID (F4), not the carrier's cost.
-- S09 (shipping-limit outliers) is added after its cut-off is measured.

DROP TABLE IF EXISTS stg.order_items CASCADE;
CREATE TABLE stg.order_items (
    order_id           text          NOT NULL REFERENCES stg.orders (order_id),
    order_item_id      integer       NOT NULL CHECK (order_item_id >= 1),
    product_id         text          NOT NULL REFERENCES stg.products (product_id),
    seller_id          text          NOT NULL REFERENCES stg.sellers (seller_id),
    shipping_limit_ts  timestamp     NOT NULL,
    price              numeric(10,2) NOT NULL CHECK (price > 0),
    freight_value      numeric(10,2) NOT NULL CHECK (freight_value >= 0),
    source_row         bigint        NOT NULL,
    PRIMARY KEY (order_id, order_item_id),
    flg_freight_zero   boolean GENERATED ALWAYS AS (freight_value = 0) STORED
);
INSERT INTO stg.order_items (order_id, order_item_id, product_id, seller_id, shipping_limit_ts,
                             price, freight_value, source_row)
SELECT order_id,
       order_item_id::integer,
       product_id,
       seller_id,
       shipping_limit_date::timestamp,
       price::numeric,
       freight_value::numeric,
       _row_num
FROM raw.olist_order_items;

CREATE INDEX ON stg.order_items (seller_id);
CREATE INDEX ON stg.order_items (product_id);
COMMENT ON TABLE stg.order_items IS 'Typed Olist order items; freight_value = freight paid by the customer (F4); S01/S03 enforced, S10 flagged';
