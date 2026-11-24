-- 00_schemas.sql
-- Creates the eight schemas of the layered architecture (Phase 2 spec, section 4).
-- Idempotent: safe to run any number of times. Run as the database owner role (hubnet).

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS model;
CREATE SCHEMA IF NOT EXISTS dq;
CREATE SCHEMA IF NOT EXISTS bi;

COMMENT ON SCHEMA raw   IS 'Byte-faithful copies of the 9 Olist CSVs; every column TEXT';
COMMENT ON SCHEMA stg   IS 'Typed, renamed and flagged source tables';
COMMENT ON SCHEMA ref   IS 'External reference tables (IBGE, ANTT, warehouse rents, IPCA) with sources';
COMMENT ON SCHEMA core  IS 'Conformed dimensions and facts at stated grains; distances';
COMMENT ON SCHEMA mart  IS 'Business-question aggregates and model input flows';
COMMENT ON SCHEMA model IS 'Python outputs: fitted models, forecasts, scenario and sensitivity results';
COMMENT ON SCHEMA dq    IS 'Data-quality check log';
COMMENT ON SCHEMA bi    IS 'Views read by Power BI (the only objects Power BI uses)';
