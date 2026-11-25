-- 45_core_fact_order.sql
-- Core order fact: one row per order with the lead-time decomposition (Phase 5, step 6d).
--
--   purchase --(handoff: seller)--> carrier --(transit: carrier)--> delivered
--
-- Rules:
--   * A duration is blank if either of its timestamps is missing or out of order.
--     If the carrier time is before the purchase (S07, 166) or the delivery is before
--     the carrier time (S07, 23), handoff and transit are both blank: we cannot tell
--     which timestamp is wrong. Carrier-before-approval (1,359) keeps its handoff,
--     because handoff starts at purchase.
--   * total_lead_days uses only purchase and delivery, so it stays valid
--     (stg guarantees delivered >= purchase).
--   * Late is defined on calendar dates (F7): date(delivered) > estimated_date.
--     days_vs_promise is signed (negative = early); it replaces the spec's days_late.
--   * include_in_service: delivered with a delivery date and with items.
--   * include_in_decomposition: also a valid carrier time and a single seller (F3),
--     because multi-seller orders have only order-level timestamps.
-- Durations are exact numeric days (epoch seconds / 86400), never float.

DROP TABLE IF EXISTS core.fact_order CASCADE;

CREATE TABLE core.fact_order (
    order_id                  text           PRIMARY KEY,
    customer_id               text           NOT NULL REFERENCES core.dim_customer (customer_id),
    order_status              text           NOT NULL,
    purchase_ts               timestamp      NOT NULL,
    approved_ts               timestamp,
    carrier_ts                timestamp,
    delivered_ts              timestamp,
    estimated_date            date           NOT NULL,
    purchase_date             date           NOT NULL REFERENCES core.dim_date (date_key),
    approval_h                numeric(10,2)  CHECK (approval_h >= 0),
    handoff_days              numeric(8,3)   CHECK (handoff_days >= 0),
    transit_days              numeric(8,3)   CHECK (transit_days >= 0),
    total_lead_days           numeric(8,3)   CHECK (total_lead_days >= 0),
    promised_days             integer        NOT NULL,
    is_delivered              boolean        NOT NULL,
    is_late                   boolean,
    days_vs_promise           integer,
    n_items                   integer        NOT NULL,
    n_sellers                 integer        NOT NULL,
    is_multi_seller           boolean        NOT NULL,
    has_items                 boolean        NOT NULL,
    include_in_service        boolean        NOT NULL,
    include_in_decomposition  boolean        NOT NULL,
    CHECK ((is_late IS NULL) = (NOT is_delivered)),
    CHECK ((total_lead_days IS NULL) = (NOT is_delivered)),
    CHECK (NOT include_in_decomposition OR (handoff_days IS NOT NULL AND transit_days IS NOT NULL))
);

WITH items AS (
    SELECT order_id,
           count(*)                   AS n_items,
           count(DISTINCT seller_id)  AS n_sellers
    FROM stg.order_items
    GROUP BY order_id
),
o AS (
    SELECT s.*,
           coalesce(i.n_items, 0)    AS n_items,
           coalesce(i.n_sellers, 0)  AS n_sellers,
           (s.order_status = 'delivered' AND s.delivered_ts IS NOT NULL) AS is_delivered,
           (s.carrier_ts IS NOT NULL
            AND NOT s.flg_carrier_before_purchase
            AND NOT s.flg_delivered_before_carrier)                   AS carrier_ok
    FROM stg.orders s
    LEFT JOIN items i ON i.order_id = s.order_id
)
INSERT INTO core.fact_order
SELECT order_id,
       customer_id,
       order_status,
       purchase_ts,
       approved_ts,
       carrier_ts,
       delivered_ts,
       estimated_date,
       purchase_ts::date,
       CASE WHEN approved_ts >= purchase_ts
            THEN round(extract(epoch FROM approved_ts - purchase_ts) / 3600, 2) END,
       CASE WHEN carrier_ok
            THEN round(extract(epoch FROM carrier_ts - purchase_ts) / 86400, 3) END,
       CASE WHEN carrier_ok AND delivered_ts IS NOT NULL
            THEN round(extract(epoch FROM delivered_ts - carrier_ts) / 86400, 3) END,
       CASE WHEN is_delivered
            THEN round(extract(epoch FROM delivered_ts - purchase_ts) / 86400, 3) END,
       estimated_date - purchase_ts::date,
       is_delivered,
       CASE WHEN is_delivered THEN delivered_ts::date > estimated_date END,
       CASE WHEN is_delivered THEN delivered_ts::date - estimated_date END,
       n_items,
       n_sellers,
       n_sellers > 1,
       n_items > 0,
       is_delivered AND n_items > 0,
       is_delivered AND n_items > 0 AND carrier_ok AND n_sellers = 1
FROM o
ORDER BY order_id;

CREATE INDEX ON core.fact_order (purchase_date);
CREATE INDEX ON core.fact_order (customer_id);
