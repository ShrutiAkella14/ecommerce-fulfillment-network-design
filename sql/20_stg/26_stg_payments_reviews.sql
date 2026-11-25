-- 26_stg_payments_reviews.sql
-- Payments: validation only (S13 proves freight_value = freight paid by the customer). PK = S01, FK = S03.
-- Reviews: deduplicated to ONE row per order (S02) - the only documented row removal in stg (spec C3).
--   Rule: latest review_answer_ts, then highest review_id (deterministic). n_reviews_raw keeps the removal countable.
--   Comment text is not used by the project and stays in raw.

DROP TABLE IF EXISTS stg.order_payments CASCADE;
CREATE TABLE stg.order_payments (
    order_id              text          NOT NULL REFERENCES stg.orders (order_id),
    payment_sequential    integer       NOT NULL,
    payment_type          text          NOT NULL,
    payment_installments  integer       NOT NULL,
    payment_value         numeric(10,2) NOT NULL CHECK (payment_value >= 0),
    source_row            bigint        NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);
INSERT INTO stg.order_payments (order_id, payment_sequential, payment_type, payment_installments,
                                payment_value, source_row)
SELECT order_id,
       payment_sequential::integer,
       payment_type,
       payment_installments::integer,
       payment_value::numeric,
       _row_num
FROM raw.olist_order_payments;

DROP TABLE IF EXISTS stg.order_reviews CASCADE;
CREATE TABLE stg.order_reviews (
    order_id           text      PRIMARY KEY REFERENCES stg.orders (order_id),
    review_id          text      NOT NULL,
    review_score       smallint  NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    review_created_ts  timestamp NOT NULL,
    review_answer_ts   timestamp,
    n_reviews_raw      integer   NOT NULL CHECK (n_reviews_raw >= 1),
    source_row         bigint    NOT NULL
);
INSERT INTO stg.order_reviews (order_id, review_id, review_score, review_created_ts, review_answer_ts,
                               n_reviews_raw, source_row)
SELECT order_id, review_id, review_score, review_created_ts, review_answer_ts, n_reviews_raw, source_row
FROM (
    SELECT order_id,
           review_id,
           review_score::smallint                         AS review_score,
           review_creation_date::timestamp                AS review_created_ts,
           review_answer_timestamp::timestamp             AS review_answer_ts,
           count(*) OVER (PARTITION BY order_id)          AS n_reviews_raw,
           row_number() OVER (PARTITION BY order_id
                              ORDER BY review_answer_timestamp::timestamp DESC NULLS LAST,
                                       review_id DESC)    AS pick,
           _row_num                                       AS source_row
    FROM raw.olist_order_reviews
) ranked
WHERE pick = 1;

COMMENT ON TABLE stg.order_payments IS 'Typed Olist payments; used only to validate freight semantics (S13)';
COMMENT ON TABLE stg.order_reviews IS 'One review per order (S02 dedupe: latest answer, then highest review_id); n_reviews_raw counts the raw reviews';
