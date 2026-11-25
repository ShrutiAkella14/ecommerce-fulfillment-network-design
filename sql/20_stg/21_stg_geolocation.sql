-- 21_stg_geolocation.sql
-- Typed geolocation points with data-quality flags. No rows are deleted; downstream steps exclude by flag.
-- G3: flg_out_of_bounds (outside lat -33.8..5.3, lng -74.0..-34.8)
-- G7: flg_exact_duplicate (identical prefix, lat, lng, city, state; first copy in file order is kept)

DROP TABLE IF EXISTS stg.geolocation CASCADE;
CREATE TABLE stg.geolocation AS
SELECT
    _row_num                                  AS source_row,
    geolocation_zip_code_prefix::char(5)      AS zip_prefix,
    geolocation_lat::numeric(9,6)             AS lat,
    geolocation_lng::numeric(9,6)             AS lng,
    geolocation_city                          AS city_raw,
    geolocation_state::char(2)                AS state,
    NOT (geolocation_lat::numeric BETWEEN -33.8 AND 5.3
         AND geolocation_lng::numeric BETWEEN -74.0 AND -34.8) AS flg_out_of_bounds,
    row_number() OVER (
        PARTITION BY geolocation_zip_code_prefix, geolocation_lat, geolocation_lng,
                     geolocation_city, geolocation_state
        ORDER BY _row_num
    ) > 1                                     AS flg_exact_duplicate
FROM raw.olist_geolocation;

ALTER TABLE stg.geolocation ADD PRIMARY KEY (source_row);
CREATE INDEX ON stg.geolocation (zip_prefix);
COMMENT ON TABLE stg.geolocation IS 'Typed Olist geolocation points; flags for G3 (out of Brazil box) and G7 (exact duplicates); no rows removed';
