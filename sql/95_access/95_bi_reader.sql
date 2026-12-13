-- 95_bi_reader.sql
-- Phase 12, step 20f: read-only access for Power BI. The login role hubnet_bi is created once by the database
-- admin (creating a role needs CREATEROLE, which hubnet does not have), never by this file. When the role exists,
-- this file gives it exactly: CONNECT to this database, USAGE on schema bi, and SELECT on every bi view - now, and
-- through default privileges on every view a later build-sql recreates. It gets nothing on raw, stg, ref, core,
-- mart, model or dq: a view runs with its owner's rights, so Power BI reads the results without being able to
-- read or change the tables behind them. When the role does not exist (CI, a fresh machine) nothing happens.
-- Runs last in build-sql, after every bi view exists. Idempotent.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hubnet_bi') THEN
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO hubnet_bi', current_database());
        GRANT USAGE ON SCHEMA bi TO hubnet_bi;
        GRANT SELECT ON ALL TABLES IN SCHEMA bi TO hubnet_bi;
        ALTER DEFAULT PRIVILEGES IN SCHEMA bi GRANT SELECT ON TABLES TO hubnet_bi;
    END IF;
END $$;
