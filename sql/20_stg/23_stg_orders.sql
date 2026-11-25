-- 23_stg_orders.sql
-- Typed orders. Constraints = BLOCK checks (S01 PK, S03 FK to stg.customers, known statuses, S07 delivered >= purchase).
-- Generated flag columns = FLAG checks (S06 status-consistent nulls, S07 timestamp sequence). No rows are deleted.
-- order_estimated_delivery_date carries no time part in the source (S08), so it is stored as a date.

DROP TABLE IF EXISTS stg.orders CASCADE;
CREATE TABLE stg.orders (
    order_id        text      PRIMARY KEY,
    customer_id     text      NOT NULL REFERENCES stg.customers (customer_id),
    order_status    text      NOT NULL CHECK (order_status IN
                        ('created', 'approved', 'invoiced', 'processing', 'shipped', 'delivered', 'canceled', 'unavailable')),
    purchase_ts     timestamp NOT NULL,
    approved_ts     timestamp,
    carrier_ts      timestamp,
    delivered_ts    timestamp,
    estimated_date  date      NOT NULL,
    source_row      bigint    NOT NULL,
    CHECK (delivered_ts IS NULL OR delivered_ts >= purchase_ts),
    flg_delivered_no_date         boolean GENERATED ALWAYS AS (order_status = 'delivered' AND delivered_ts IS NULL) STORED,
    flg_delivered_no_carrier_date boolean GENERATED ALWAYS AS (order_status = 'delivered' AND carrier_ts IS NULL) STORED,
    flg_delivered_no_approval     boolean GENERATED ALWAYS AS (order_status = 'delivered' AND approved_ts IS NULL) STORED,
    flg_canceled_with_delivery    boolean GENERATED ALWAYS AS (order_status = 'canceled' AND delivered_ts IS NOT NULL) STORED,
    flg_carrier_before_purchase   boolean GENERATED ALWAYS AS (coalesce(carrier_ts < purchase_ts, false)) STORED,
    flg_carrier_before_approved   boolean GENERATED ALWAYS AS (coalesce(carrier_ts < approved_ts, false)) STORED,
    flg_delivered_before_carrier  boolean GENERATED ALWAYS AS (coalesce(delivered_ts < carrier_ts, false)) STORED
);
INSERT INTO stg.orders (order_id, customer_id, order_status, purchase_ts, approved_ts, carrier_ts,
                        delivered_ts, estimated_date, source_row)
SELECT order_id,
       customer_id,
       order_status,
       order_purchase_timestamp::timestamp,
       order_approved_at::timestamp,
       order_delivered_carrier_date::timestamp,
       order_delivered_customer_date::timestamp,
       order_estimated_delivery_date::timestamp::date,
       _row_num
FROM raw.olist_orders;

CREATE INDEX ON stg.orders (customer_id);
COMMENT ON TABLE stg.orders IS 'Typed Olist orders; constraints enforce S01/S03/S07, generated flags record S06/S07 issues';
