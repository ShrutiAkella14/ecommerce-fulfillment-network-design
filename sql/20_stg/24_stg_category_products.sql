-- 24_stg_category_products.sql
-- Category translation (71 source rows + 2 manual rows, S12) and typed products (S11/S12 flags).
-- The FK from products.category to the translation table proves every non-null category has an English label.
-- Source misspellings (lenght) are renamed here; raw keeps the original spelling.

DROP TABLE IF EXISTS stg.category_translation CASCADE;
CREATE TABLE stg.category_translation (
    category     text    PRIMARY KEY,
    category_en  text    NOT NULL,
    is_manual    boolean NOT NULL DEFAULT false
);
INSERT INTO stg.category_translation (category, category_en)
SELECT product_category_name, product_category_name_english
FROM raw.product_category_name_translation;
INSERT INTO stg.category_translation (category, category_en, is_manual) VALUES
    ('pc_gamer', 'pc_gamer', true),
    ('portateis_cozinha_e_preparadores_de_alimentos', 'portable_kitchen_and_food_preparers', true);

DROP TABLE IF EXISTS stg.products CASCADE;
CREATE TABLE stg.products (
    product_id                  text    PRIMARY KEY,
    category                    text    REFERENCES stg.category_translation (category),
    product_name_length         integer,
    product_description_length  integer,
    photos_qty                  integer,
    weight_g                    numeric CHECK (weight_g >= 0),
    length_cm                   numeric CHECK (length_cm > 0),
    height_cm                   numeric CHECK (height_cm > 0),
    width_cm                    numeric CHECK (width_cm > 0),
    source_row                  bigint  NOT NULL,
    flg_weight_missing    boolean GENERATED ALWAYS AS (weight_g IS NULL) STORED,
    flg_weight_zero       boolean GENERATED ALWAYS AS (coalesce(weight_g = 0, false)) STORED,
    flg_dims_missing      boolean GENERATED ALWAYS AS (length_cm IS NULL OR height_cm IS NULL OR width_cm IS NULL) STORED,
    flg_category_missing  boolean GENERATED ALWAYS AS (category IS NULL) STORED
);
INSERT INTO stg.products (product_id, category, product_name_length, product_description_length, photos_qty,
                          weight_g, length_cm, height_cm, width_cm, source_row)
SELECT product_id,
       nullif(trim(product_category_name), ''),
       nullif(product_name_lenght, '')::numeric::integer,
       nullif(product_description_lenght, '')::numeric::integer,
       nullif(product_photos_qty, '')::numeric::integer,
       nullif(product_weight_g, '')::numeric,
       nullif(product_length_cm, '')::numeric,
       nullif(product_height_cm, '')::numeric,
       nullif(product_width_cm, '')::numeric,
       _row_num
FROM raw.olist_products;

COMMENT ON TABLE stg.category_translation IS 'English category labels: 71 from source + 2 manual rows (is_manual) for untranslated categories (S12)';
COMMENT ON TABLE stg.products IS 'Typed Olist products; FK proves every category is translated; S11/S12 flags; no rows deleted';
