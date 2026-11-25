-- 25_stg_order_items.sql
-- Typed order items. PK (order_id, order_item_id) = S01; FKs to orders, products, sellers = S03.
-- price > 0 and freight_value >= 0 are BLOCK rules; zero freight is a FLAG (S10).
-- freight_value is the freight the CUSTOMER PAID (F4), not the carrier's cost.
-- S09: flg_shipping_limit_outlier = shipping limit more than 60 days after purchase (ASM, CN-26).
--   Measured: p50 6.0 d, p99 19.0 d, p99.9 36.0 d, max 1,056 d; 10 of 100,010 shipments exceed 60 d.
--   It needs orders.purchase_ts, so it is computed in the INSERT, not as a generated column.
--   LEFT JOIN on purpose: an orphan item must reach the FK and fail loudly, never be dropped silently.
--   Excluded from the dispatch-compliance KPI only; the shipment stays in demand, freight and flows.

DROP TABLE IF EXISTS stg.order_items CASCADE;
CREATE TABLE stg.order_items (
    order_id                    text          NOT NULL REFERENCES stg.orders (order_id),
    order_item_id               integer       NOT NULL CHECK (order_item_id >= 1),
    product_id                  text          NOT NULL REFERENCES stg.products (product_id),
    seller_id                   text          NOT NULL REFERENCES stg.sellers (seller_id),
    shipping_limit_ts           timestamp     NOT NULL,
    price                       numeric(10,2) NOT NULL CHECK (price > 0),
    freight_value               numeric(10,2) NOT NULL CHECK (freight_value >= 0),
    source_row                  bigint        NOT NULL,
    flg_shipping_limit_outlier  boolean       NOT NULL,
    PRIMARY KEY (order_id, order_item_id),
    flg_freight_zero            boolean GENERATED ALWAYS AS (freight_value = 0) STORED
);
INSERT INTO stg.order_items (order_id, order_item_id, product_id, seller_id, shipping_limit_ts,
                             price, freight_value, source_row, flg_shipping_limit_outlier)
SELECT i.order_id,
       i.order_item_id::integer,
       i.product_id,
       i.seller_id,
       i.shipping_limit_date::timestamp,
       i.price::numeric,
       i.freight_value::numeric,
       i._row_num,
       i.shipping_limit_date::timestamp > o.purchase_ts + interval '60 days'
FROM raw.olist_order_items i
LEFT JOIN stg.orders o ON o.order_id = i.order_id;

CREATE INDEX ON stg.order_items (seller_id);
CREATE INDEX ON stg.order_items (product_id);
COMMENT ON TABLE stg.order_items IS 'Typed Olist order items; freight_value = freight paid by the customer (F4); S01/S03 enforced, S09/S10 flagged';
