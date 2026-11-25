-- 43_core_dim_product.sql
-- Core product dimension: weight, dimensions, cubic and billable kg (Phase 5, step 6b).
--
--   weight_kg   = weight_g / 1000
--   cubic_kg    = length_cm * height_cm * width_cm / 6000  (Correios divisor, EXT)
--   billable_kg = greatest(weight_kg, cubic_kg) for one unit
-- A parcel's billable kg uses the box rule, max(sum actual, sum cubic),
-- and is computed in core.fact_shipment, not here.
--
-- Fill-in rules (approved Nov 25, 2026):
--   weight 0 or missing, category known -> median weight of the category's
--                                          products with weight > 0  (category_median)
--   dims missing, category known        -> median length, height, width of the
--                                          category's products with dims (category_median)
--   no category and no data             -> left blank (excluded)
-- A weight of 0 is treated as missing: it is not a real weight.
-- dims_source is an addition to the frozen spec (CN-41): the zero-weight products
-- have observed dims but an estimated weight, so one label cannot describe both.
-- Null categories are labeled 'unknown' (rule S12).

DROP TABLE IF EXISTS core.dim_product CASCADE;

CREATE TABLE core.dim_product (
    product_id     text           PRIMARY KEY,
    category       text,
    category_en    text           NOT NULL,
    weight_kg      numeric(14,4)  CHECK (weight_kg > 0),
    length_cm      numeric(8,2)   CHECK (length_cm > 0),
    height_cm      numeric(8,2)   CHECK (height_cm > 0),
    width_cm       numeric(8,2)   CHECK (width_cm > 0),
    cubic_kg       numeric(14,4)  CHECK (cubic_kg > 0),
    billable_kg    numeric(14,4),
    weight_source  text           NOT NULL
                   CHECK (weight_source IN ('observed', 'category_median', 'excluded')),
    dims_source    text           NOT NULL
                   CHECK (dims_source IN ('observed', 'category_median', 'excluded')),
    CHECK ((weight_source = 'excluded') = (weight_kg IS NULL)),
    CHECK ((dims_source = 'excluded') = (cubic_kg IS NULL)),
    CHECK ((billable_kg IS NULL) = (weight_kg IS NULL OR cubic_kg IS NULL)),
    CHECK (billable_kg IS NULL OR (billable_kg >= weight_kg AND billable_kg >= cubic_kg))
);

WITH med AS (
    SELECT category,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY weight_g)
               FILTER (WHERE weight_g > 0)            AS med_weight_g,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY length_cm)
               FILTER (WHERE NOT flg_dims_missing)    AS med_length_cm,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY height_cm)
               FILTER (WHERE NOT flg_dims_missing)    AS med_height_cm,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY width_cm)
               FILTER (WHERE NOT flg_dims_missing)    AS med_width_cm
    FROM stg.products
    WHERE category IS NOT NULL
    GROUP BY category
),
p AS (
    SELECT s.product_id,
           s.category,
           coalesce(t.category_en, 'unknown') AS category_en,
           CASE WHEN s.weight_g > 0               THEN s.weight_g
                WHEN m.med_weight_g IS NOT NULL   THEN m.med_weight_g::numeric
           END AS weight_g,
           CASE WHEN s.weight_g > 0               THEN 'observed'
                WHEN m.med_weight_g IS NOT NULL   THEN 'category_median'
                ELSE 'excluded'
           END AS weight_source,
           CASE WHEN NOT s.flg_dims_missing       THEN s.length_cm
                WHEN m.med_length_cm IS NOT NULL  THEN m.med_length_cm::numeric
           END AS length_cm,
           CASE WHEN NOT s.flg_dims_missing       THEN s.height_cm
                WHEN m.med_height_cm IS NOT NULL  THEN m.med_height_cm::numeric
           END AS height_cm,
           CASE WHEN NOT s.flg_dims_missing       THEN s.width_cm
                WHEN m.med_width_cm IS NOT NULL   THEN m.med_width_cm::numeric
           END AS width_cm,
           CASE WHEN NOT s.flg_dims_missing       THEN 'observed'
                WHEN m.med_length_cm IS NOT NULL  THEN 'category_median'
                ELSE 'excluded'
           END AS dims_source
    FROM stg.products s
    LEFT JOIN stg.category_translation t ON t.category = s.category
    LEFT JOIN med m                      ON m.category = s.category
)
INSERT INTO core.dim_product
    (product_id, category, category_en, weight_kg, length_cm, height_cm, width_cm,
     cubic_kg, billable_kg, weight_source, dims_source)
SELECT product_id,
       category,
       category_en,
       round(weight_g / 1000, 4),
       round(length_cm, 2),
       round(height_cm, 2),
       round(width_cm, 2),
       round(length_cm * height_cm * width_cm / 6000, 4),
       CASE WHEN weight_g IS NOT NULL AND length_cm IS NOT NULL
            THEN greatest(round(weight_g / 1000, 4),
                          round(length_cm * height_cm * width_cm / 6000, 4))
       END,
       weight_source,
       dims_source
FROM p
ORDER BY product_id;
