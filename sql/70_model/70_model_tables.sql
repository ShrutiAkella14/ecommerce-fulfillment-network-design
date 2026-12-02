-- 70_model_tables.sql
-- Model results written by Python (spec Sec. 5 "model"; CN-60). CREATE ... IF NOT EXISTS, the same
-- pattern as dq.run: `hubnet build-sql` never wipes model history. Every row carries run_id.
-- Changing these tables later needs an explicit ALTER: IF NOT EXISTS does not modify an existing table.
--   model.run               one row per model command run, with git commit and PASS/FAIL (CN-61)
--   model.freight_fit       one row per freight run: settings, gates, design-year price level
--   model.freight_fit_coef  one row per FM1 term: estimate, standard error, t, p
--   model.freight_fit_eval  validation metrics, overall and by region / distance band (gate c)
--   model.freight_fit_range distance range of the fit window, for the hub-leg range guard
--   model.transit_fit       one row per transit run: settings, gates, design-year shift (CN-66)
--   model.transit_fit_coef  one row per TM1 term: estimate, standard error, t, p
--   model.transit_fit_eval  T0 / TM1 median-days MAE, overall and by destination region
--   model.transit_calibration predicted vs observed % of parcels within D days (gates b, c)
--   model.transit_resid     sorted residuals of the design month: the empirical distribution
--   model.transit_fit_range distance range of the fit window, for the hub-leg range guard

CREATE TABLE IF NOT EXISTS model.run (
    run_id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    command         text        NOT NULL,
    git_commit      text,
    hubnet_version  text        NOT NULL,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    status          text        CHECK (status IN ('PASS', 'FAIL')),
    note            text
);

-- Commands are listed in a named constraint so a new command is one edit here (idempotent).
ALTER TABLE model.run DROP CONSTRAINT IF EXISTS run_command_check;
ALTER TABLE model.run ADD CONSTRAINT run_command_check CHECK (command IN ('fit-freight', 'fit-transit'));

CREATE TABLE IF NOT EXISTS model.freight_fit (
    run_id               bigint         PRIMARY KEY REFERENCES model.run (run_id),
    fit_first_month      date           NOT NULL,
    fit_last_month       date           NOT NULL,
    window_months        smallint       NOT NULL CHECK (window_months > 0),
    n_parcels            integer        NOT NULL CHECK (n_parcels > 0),
    n_below_min_freight  integer        NOT NULL CHECK (n_below_min_freight >= 0),
    weight_col           text           NOT NULL CHECK (weight_col IN ('actual_kg', 'billable_kg')),
    min_freight          numeric(8,2)   NOT NULL,
    distance_floor_km    numeric(8,2)   NOT NULL,
    distance_knots_km    integer[]      NOT NULL,
    base_month           date           NOT NULL,
    r2_log               numeric(6,4)   NOT NULL,
    design_level_factor  numeric(14,6)  NOT NULL CHECK (design_level_factor > 0),
    level_first_month    date           NOT NULL,
    level_last_month     date           NOT NULL,
    holdout_first_month  date           NOT NULL,
    holdout_last_month   date           NOT NULL,
    gate_a_pass          boolean        NOT NULL,
    gate_b_pass          boolean        NOT NULL,
    gate_c_pass          boolean        NOT NULL,
    CHECK (fit_first_month <= fit_last_month),
    CHECK (level_first_month <= level_last_month),
    CHECK (holdout_first_month <= holdout_last_month)
);

CREATE TABLE IF NOT EXISTS model.freight_fit_coef (
    run_id     bigint            NOT NULL REFERENCES model.run (run_id),
    term       text              NOT NULL,
    estimate   double precision  NOT NULL,
    std_error  double precision  NOT NULL,
    t_value    double precision  NOT NULL,
    p_value    double precision  NOT NULL,
    PRIMARY KEY (run_id, term)
);

CREATE TABLE IF NOT EXISTS model.freight_fit_eval (
    run_id              bigint         NOT NULL REFERENCES model.run (run_id),
    model               text           NOT NULL CHECK (model IN ('B0', 'FM1')),
    group_key           text           NOT NULL CHECK (group_key IN ('all', 'dest_region', 'origin_region', 'km_band')),
    group_value         text           NOT NULL,
    n_parcels           integer        NOT NULL CHECK (n_parcels > 0),
    share_of_spend_pct  numeric(8,4)   NOT NULL,
    mae                 numeric(12,4),
    total_error_pct     numeric(10,4)  NOT NULL,
    gated               boolean        NOT NULL,
    passes              boolean        NOT NULL,
    PRIMARY KEY (run_id, model, group_key, group_value)
);

CREATE TABLE IF NOT EXISTS model.freight_fit_range (
    run_id      bigint         NOT NULL REFERENCES model.run (run_id),
    same_state  boolean        NOT NULL,
    n_parcels   integer        NOT NULL CHECK (n_parcels > 0),
    min_km      numeric(10,3)  NOT NULL,
    max_km      numeric(10,3)  NOT NULL,
    CHECK (min_km <= max_km),
    PRIMARY KEY (run_id, same_state)
);

CREATE TABLE IF NOT EXISTS model.transit_fit (
    run_id               bigint         PRIMARY KEY REFERENCES model.run (run_id),
    fit_first_month      date           NOT NULL,
    fit_last_month       date           NOT NULL,
    window_months        smallint       NOT NULL CHECK (window_months > 0),
    n_parcels            integer        NOT NULL CHECK (n_parcels > 0),
    distance_floor_km    numeric(8,2)   NOT NULL,
    min_transit_days     numeric(6,3)   NOT NULL,
    base_month           date           NOT NULL,
    r2_log               numeric(6,4)   NOT NULL,
    trend_phi            numeric(4,2)   NOT NULL CHECK (trend_phi BETWEEN 0 AND 1),
    design_shift         double precision NOT NULL,
    resid_month          date           NOT NULL,
    n_resid              integer        NOT NULL CHECK (n_resid > 0),
    holdout_first_month  date           NOT NULL,
    holdout_last_month   date           NOT NULL,
    gate_a_pass          boolean        NOT NULL,
    gate_b_pass          boolean        NOT NULL,
    gate_c_pass          boolean        NOT NULL,
    CHECK (fit_first_month <= fit_last_month),
    CHECK (holdout_first_month <= holdout_last_month)
);

CREATE TABLE IF NOT EXISTS model.transit_fit_coef (
    run_id     bigint            NOT NULL REFERENCES model.run (run_id),
    term       text              NOT NULL,
    estimate   double precision  NOT NULL,
    std_error  double precision  NOT NULL,
    t_value    double precision  NOT NULL,
    p_value    double precision  NOT NULL,
    PRIMARY KEY (run_id, term)
);

CREATE TABLE IF NOT EXISTS model.transit_fit_eval (
    run_id       bigint         NOT NULL REFERENCES model.run (run_id),
    model        text           NOT NULL CHECK (model IN ('T0', 'TM1')),
    group_key    text           NOT NULL CHECK (group_key IN ('all', 'dest_region')),
    group_value  text           NOT NULL,
    n_parcels    integer        NOT NULL CHECK (n_parcels > 0),
    mae_days     numeric(10,4)  NOT NULL,
    PRIMARY KEY (run_id, model, group_key, group_value)
);

CREATE TABLE IF NOT EXISTS model.transit_calibration (
    run_id         bigint         NOT NULL REFERENCES model.run (run_id),
    group_key      text           NOT NULL CHECK (group_key IN ('all', 'dest_region')),
    group_value    text           NOT NULL,
    d_days         smallint       NOT NULL CHECK (d_days > 0),
    n_parcels      integer        NOT NULL CHECK (n_parcels > 0),
    share_pct      numeric(8,4)   NOT NULL,
    predicted_pct  numeric(8,4)   NOT NULL,
    observed_pct   numeric(8,4)   NOT NULL,
    diff_pp        numeric(8,4)   NOT NULL,
    gated          boolean        NOT NULL,
    passes         boolean        NOT NULL,
    PRIMARY KEY (run_id, group_key, group_value, d_days)
);

CREATE TABLE IF NOT EXISTS model.transit_resid (
    run_id  bigint            NOT NULL REFERENCES model.run (run_id),
    rank    integer           NOT NULL CHECK (rank > 0),
    resid   double precision  NOT NULL,
    PRIMARY KEY (run_id, rank)
);

CREATE TABLE IF NOT EXISTS model.transit_fit_range (
    run_id      bigint         NOT NULL REFERENCES model.run (run_id),
    same_state  boolean        NOT NULL,
    n_parcels   integer        NOT NULL CHECK (n_parcels > 0),
    min_km      numeric(10,3)  NOT NULL,
    max_km      numeric(10,3)  NOT NULL,
    CHECK (min_km <= max_km),
    PRIMARY KEY (run_id, same_state)
);

COMMENT ON TABLE model.run IS 'One row per model command run (fit-freight, fit-transit), with git commit and PASS/FAIL; never wiped by build-sql';
COMMENT ON TABLE model.freight_fit IS 'FM1 freight model per run: fit window, settings, gates (a, b, c) and design-year price level (CN-56)';
COMMENT ON TABLE model.freight_fit_coef IS 'FM1 coefficients per run: log-scale estimate, standard error, t and p for every term';
COMMENT ON TABLE model.freight_fit_eval IS 'Freight validation per run: one-month-ahead metrics for B0 and FM1, overall and by region / distance band';
COMMENT ON TABLE model.freight_fit_range IS 'Model distance range (km) of the fit window by same_state: hub legs outside it are flagged, not priced';
COMMENT ON TABLE model.transit_fit IS 'TM1 transit model per run: fit window, settings, damped-trend phi, design-year log shift, residual month, gates (a, b, c)';
COMMENT ON TABLE model.transit_fit_coef IS 'TM1 coefficients per run: log-scale estimate, standard error, t and p for every term';
COMMENT ON TABLE model.transit_fit_eval IS 'Transit validation per run: one-month-ahead median-days MAE for T0 and TM1, overall and by destination region';
COMMENT ON TABLE model.transit_calibration IS 'Transit calibration per run: predicted vs observed % of total lead time within D days, overall and by destination region';
COMMENT ON TABLE model.transit_resid IS 'Sorted TM1 residuals of the design month (log scale), one per row: the empirical distribution used for P(lead time <= D)';
COMMENT ON TABLE model.transit_fit_range IS 'Model distance range (km) of the transit fit window by same_state: hub legs outside it are flagged';
