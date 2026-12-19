-- 42_core_dim_date_state.sql
-- Core calendar and state dimensions (Phase 5, step 6a).
--
-- core.dim_date is the single source of the project's time windows (spec F5):
--   analysis window  Jan 2017 - Jul 2018  (19 complete months; Aug 2018 truncated, CN-67/69)
--   base year        Aug 2017 - Jul 2018  (last 12 complete months, CN-68)
--   design year      Aug 2018 - Jul 2019  (forecast horizon, CN-68)
-- Marts, Python and Power BI read these flags. Two SQL files still type the dates themselves:
-- the IPCA basis (32_ref_price_index.sql) and gate G2 (91_dq_checks.sql).
-- The calendar spans 2016-01-01 to 2020-12-31 so every source date has a row
-- (purchases start Sep 2016; shipping-limit outliers run to Apr 2020).

DROP TABLE IF EXISTS core.dim_date CASCADE;

CREATE TABLE core.dim_date (
    date_key            date      PRIMARY KEY,
    year                smallint  NOT NULL,
    month               smallint  NOT NULL CHECK (month BETWEEN 1 AND 12),
    month_start         date      NOT NULL,
    month_label         char(7)   NOT NULL,
    iso_dow             smallint  NOT NULL CHECK (iso_dow BETWEEN 1 AND 7),
    is_analysis_window  boolean   NOT NULL,
    is_base_year        boolean   NOT NULL,
    is_design_year      boolean   NOT NULL
);

INSERT INTO core.dim_date
SELECT g.d::date,
       extract(year FROM g.d)::smallint,
       extract(month FROM g.d)::smallint,
       date_trunc('month', g.d)::date,
       to_char(g.d, 'YYYY-MM'),
       extract(isodow FROM g.d)::smallint,
       g.d >= date '2017-01-01' AND g.d < date '2018-08-01',
       g.d >= date '2017-08-01' AND g.d < date '2018-08-01',
       g.d >= date '2018-08-01' AND g.d < date '2019-08-01'
FROM generate_series(date '2016-01-01', date '2020-12-31', interval '1 day') AS g(d);

-- core.dim_state: conformed state dimension. Facts join here; ref.state_region
-- stays the cited source (IBGE).
DROP TABLE IF EXISTS core.dim_state CASCADE;

CREATE TABLE core.dim_state (
    state        char(2)  PRIMARY KEY,
    state_name   text     NOT NULL,
    region_code  text     NOT NULL,
    region_name  text     NOT NULL
);

INSERT INTO core.dim_state (state, state_name, region_code, region_name)
SELECT state, state_name, region_code, region_name
FROM ref.state_region
ORDER BY state;
