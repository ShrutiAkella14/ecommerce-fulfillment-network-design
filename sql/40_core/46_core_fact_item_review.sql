-- 46_core_fact_item_review.sql
-- Core unit-level item fact and one-review-per-order fact (Phase 5, step 6e).
--
-- core.fact_order_item: one row per unit (F1). core.fact_shipment sums these rows,
-- so every shipment total traces back to its units (reconciliation check C01).
-- Foreign keys make an orphan unit (unknown order, product or seller) fail the build.
-- core.fact_review: one review per order, already deduplicated in stg (F11);
-- n_reviews_raw keeps the dedupe visible. Used for BQ08 (does lateness hurt reviews?).

DROP TABLE IF EXISTS core.fact_order_item CASCADE;

CREATE TABLE core.fact_order_item (
    order_id           text           NOT NULL REFERENCES core.fact_order (order_id),
    order_item_id      integer        NOT NULL CHECK (order_item_id >= 1),
    product_id         text           NOT NULL REFERENCES core.dim_product (product_id),
    seller_id          text           NOT NULL REFERENCES core.dim_seller (seller_id),
    shipping_limit_ts  timestamp      NOT NULL,
    price              numeric(12,2)  NOT NULL CHECK (price > 0),
    freight_value      numeric(12,2)  NOT NULL CHECK (freight_value >= 0),
    is_freight_zero    boolean        NOT NULL,
    is_limit_outlier   boolean        NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);

INSERT INTO core.fact_order_item
SELECT order_id,
       order_item_id,
       product_id,
       seller_id,
       shipping_limit_ts,
       price,
       freight_value,
       flg_freight_zero,
       flg_shipping_limit_outlier
FROM stg.order_items
ORDER BY order_id, order_item_id;

CREATE INDEX ON core.fact_order_item (order_id, seller_id);
CREATE INDEX ON core.fact_order_item (product_id);

DROP TABLE IF EXISTS core.fact_review CASCADE;

CREATE TABLE core.fact_review (
    order_id          text      PRIMARY KEY REFERENCES core.fact_order (order_id),
    review_id         text      NOT NULL,
    review_score      smallint  NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    review_date       date      NOT NULL,
    review_answer_ts  timestamp,
    n_reviews_raw     integer   NOT NULL CHECK (n_reviews_raw >= 1)
);

INSERT INTO core.fact_review
SELECT order_id,
       review_id,
       review_score,
       review_created_ts::date,
       review_answer_ts,
       n_reviews_raw
FROM stg.order_reviews
ORDER BY order_id;
