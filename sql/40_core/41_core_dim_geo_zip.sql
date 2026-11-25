-- 41_core_dim_geo_zip.sql
-- One representative point per 5-digit zip prefix (Phase 2 spec section 5; decisions D1-D4, approved 2026-11-24).
-- Clean points = stg.geolocation rows that are in the Brazil box and not exact duplicates.
-- geo_source fallback order: prefix_median -> cep3_median -> state_median -> unresolved (must never occur).
-- Flags: flg_wide_spread (P95 spread > 50 km), flg_multi_state, flg_seller_state_mismatch (applies to seller endpoints only; seller origin state is taken from this table, not the stated seller_state).
-- Note: customer and seller prefixes are read from raw until stg.customers / stg.sellers exist (step 4).

DROP TABLE IF EXISTS core.dim_geo_zip;
CREATE TABLE core.dim_geo_zip AS
WITH clean AS (
    SELECT zip_prefix, lat::float8 AS lat, lng::float8 AS lng, state
    FROM stg.geolocation
    WHERE NOT flg_out_of_bounds AND NOT flg_exact_duplicate
),
prefix_med AS (
    SELECT zip_prefix,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lat) AS lat,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lng) AS lng,
           count(*)                                          AS n_points,
           mode() WITHIN GROUP (ORDER BY state)              AS state,
           array_agg(DISTINCT state ORDER BY state)          AS states
    FROM clean
    GROUP BY zip_prefix
),
prefix_spread AS (
    SELECT c.zip_prefix,
           percentile_cont(0.95) WITHIN GROUP (
               ORDER BY core.fn_haversine_km(m.lat, m.lng, c.lat, c.lng)) AS spread_p95_km
    FROM clean c
    JOIN prefix_med m ON m.zip_prefix = c.zip_prefix
    GROUP BY c.zip_prefix
),
cep3_med AS (
    SELECT left(zip_prefix, 3) AS cep3,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lat) AS lat,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lng) AS lng
    FROM clean
    GROUP BY 1
),
state_med AS (
    SELECT state,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lat) AS lat,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY lng) AS lng
    FROM clean
    GROUP BY state
),
used AS (
    SELECT customer_zip_code_prefix AS zip_prefix, customer_state AS stated_state FROM raw.olist_customers
    UNION
    SELECT seller_zip_code_prefix, seller_state FROM raw.olist_sellers
),
used_state AS (
    SELECT zip_prefix, min(stated_state) AS stated_state
    FROM used
    GROUP BY zip_prefix
),
seller_mismatch AS (
    SELECT DISTINCT s.seller_zip_code_prefix AS zip_prefix
    FROM raw.olist_sellers s
    JOIN prefix_med pm ON pm.zip_prefix = s.seller_zip_code_prefix
    WHERE NOT (s.seller_state = ANY (pm.states))
),
universe AS (
    SELECT zip_prefix FROM prefix_med
    UNION
    SELECT zip_prefix FROM used_state
)
SELECT
    u.zip_prefix::char(5)                               AS zip_prefix,
    left(u.zip_prefix, 3)::char(3)                      AS cep3,
    coalesce(pm.state, us.stated_state)::char(2)        AS state,
    CASE WHEN pm.zip_prefix IS NOT NULL THEN 'prefix_median'
         WHEN c3.cep3 IS NOT NULL       THEN 'cep3_median'
         WHEN sm.state IS NOT NULL      THEN 'state_median'
         ELSE 'unresolved' END                          AS geo_source,
    coalesce(pm.lat, c3.lat, sm.lat)                    AS lat,
    coalesce(pm.lng, c3.lng, sm.lng)                    AS lng,
    coalesce(pm.n_points, 0)                            AS n_points,
    ps.spread_p95_km,
    coalesce(ps.spread_p95_km > 50, false)              AS flg_wide_spread,
    coalesce(cardinality(pm.states) > 1, false)         AS flg_multi_state,
    (mm.zip_prefix IS NOT NULL)                         AS flg_seller_state_mismatch,
    (us.zip_prefix IS NOT NULL)                         AS is_used
FROM universe u
LEFT JOIN prefix_med      pm ON pm.zip_prefix = u.zip_prefix
LEFT JOIN prefix_spread   ps ON ps.zip_prefix = u.zip_prefix
LEFT JOIN used_state      us ON us.zip_prefix = u.zip_prefix
LEFT JOIN cep3_med        c3 ON pm.zip_prefix IS NULL AND c3.cep3 = left(u.zip_prefix, 3)
LEFT JOIN state_med       sm ON pm.zip_prefix IS NULL AND sm.state = us.stated_state
LEFT JOIN seller_mismatch mm ON mm.zip_prefix = u.zip_prefix;

ALTER TABLE core.dim_geo_zip ADD PRIMARY KEY (zip_prefix);
COMMENT ON TABLE core.dim_geo_zip IS 'One representative point per zip prefix with geo_source fallback (prefix -> CEP3 -> state median) and quality flags';
