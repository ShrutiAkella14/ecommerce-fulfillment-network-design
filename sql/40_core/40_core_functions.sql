-- 40_core_functions.sql
-- The project's single distance implementation (Phase 2 spec, section 4, rule 5).
-- Great-circle distance in km on a sphere of radius 6371.0088 km (mean Earth radius).
-- least(1.0, ...) protects asin from floating-point values slightly above 1.

CREATE OR REPLACE FUNCTION core.fn_haversine_km(
    lat1 double precision, lng1 double precision,
    lat2 double precision, lng2 double precision
) RETURNS double precision
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN 2 * 6371.0088 * asin(least(1.0, sqrt(
           power(sin(radians(lat2 - lat1) / 2), 2)
         + cos(radians(lat1)) * cos(radians(lat2)) * power(sin(radians(lng2 - lng1) / 2), 2)
       )));

COMMENT ON FUNCTION core.fn_haversine_km(double precision, double precision, double precision, double precision)
    IS 'Great-circle distance in km (haversine, R = 6371.0088 km); the only distance implementation in the project';
