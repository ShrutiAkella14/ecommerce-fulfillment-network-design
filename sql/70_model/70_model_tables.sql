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
--   model.forecast_eval     every scored rolling-origin forecast: series x method x origin x h (CN-71)
--   model.forecast_metric   MAE, RMSE, MAPE, bias, MASE per series x method x h; selected flag
--   model.forecast_design_year  design-year paths Aug 2018 - Jul 2019 for every method
--   model.forecast_summary  one row per series: selected method, CN-70 band, growth g, design kg
--   model.network_input     one row per inputs run: source runs, settings, derived costs, checks (CN-75)
--   model.network_hub / network_lane / network_commodity  hubs x size, lanes, commodities per inputs run
--   model.route_option      direct and hub routes per commodity: cost, tau, P(lead <= D) (spec Sec. 5)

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
ALTER TABLE model.run ADD CONSTRAINT run_command_check CHECK (command IN ('fit-freight', 'fit-transit', 'forecast', 'inputs'));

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

COMMENT ON TABLE model.run IS 'One row per model command run (fit-freight, fit-transit, forecast, inputs), with git commit and PASS/FAIL; never wiped by build-sql';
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

CREATE TABLE IF NOT EXISTS model.forecast_eval (
    run_id            bigint            NOT NULL REFERENCES model.run (run_id),
    series            text              NOT NULL CHECK (series IN ('ALL', 'N', 'NE', 'CO', 'SE', 'S')),
    method            text              NOT NULL CHECK (method IN ('naive', 'ma3', 'ses', 'holt')),
    origin_month      date              NOT NULL,
    target_month      date              NOT NULL,
    h                 smallint          NOT NULL CHECK (h > 0),
    train_last_month  date              NOT NULL,
    actual            double precision  NOT NULL,
    forecast          double precision  NOT NULL,
    error             double precision  NOT NULL,
    scale             double precision  NOT NULL CHECK (scale > 0),
    alpha             numeric(4,2),
    beta              numeric(4,2),
    CHECK (train_last_month < target_month),
    PRIMARY KEY (run_id, series, method, origin_month, h)
);

CREATE TABLE IF NOT EXISTS model.forecast_metric (
    run_id    bigint            NOT NULL REFERENCES model.run (run_id),
    series    text              NOT NULL CHECK (series IN ('ALL', 'N', 'NE', 'CO', 'SE', 'S')),
    method    text              NOT NULL CHECK (method IN ('naive', 'ma3', 'ses', 'holt')),
    h         smallint          NOT NULL CHECK (h > 0),
    n_pairs   integer           NOT NULL CHECK (n_pairs > 0),
    mae       double precision  NOT NULL,
    rmse      double precision  NOT NULL,
    mape_pct  double precision,
    bias      double precision  NOT NULL,
    mase      double precision  NOT NULL,
    selected  boolean           NOT NULL,
    PRIMARY KEY (run_id, series, method, h)
);

CREATE TABLE IF NOT EXISTS model.forecast_design_year (
    run_id    bigint            NOT NULL REFERENCES model.run (run_id),
    series    text              NOT NULL CHECK (series IN ('ALL', 'N', 'NE', 'CO', 'SE', 'S')),
    method    text              NOT NULL CHECK (method IN ('naive', 'ma3', 'ses', 'holt')),
    month     date              NOT NULL,
    h         smallint          NOT NULL CHECK (h > 0),
    forecast  double precision  NOT NULL,
    selected  boolean           NOT NULL,
    PRIMARY KEY (run_id, series, method, month)
);

CREATE TABLE IF NOT EXISTS model.forecast_summary (
    run_id               bigint            NOT NULL REFERENCES model.run (run_id),
    series               text              NOT NULL CHECK (series IN ('ALL', 'N', 'NE', 'CO', 'SE', 'S')),
    method               text              NOT NULL CHECK (method IN ('naive', 'ma3', 'ses', 'holt')),
    mean_mase            double precision  NOT NULL,
    band_mape_pct        double precision  NOT NULL CHECK (band_mape_pct >= 0 AND band_mape_pct < 100),
    alpha                numeric(4,2),
    beta                 numeric(4,2),
    origin_month         date              NOT NULL,
    first_month          date              NOT NULL,
    last_month           date              NOT NULL,
    annual_low           double precision  NOT NULL,
    annual_central       double precision  NOT NULL,
    annual_high          double precision  NOT NULL,
    base_year_shipments  double precision  NOT NULL CHECK (base_year_shipments > 0),
    g_low                double precision  NOT NULL,
    g_central            double precision  NOT NULL,
    g_high               double precision  NOT NULL,
    base_year_kg         double precision  NOT NULL CHECK (base_year_kg > 0),
    kg_per_shipment      double precision  NOT NULL CHECK (kg_per_shipment > 0),
    design_kg_low        double precision  NOT NULL,
    design_kg_central    double precision  NOT NULL,
    design_kg_high       double precision  NOT NULL,
    CHECK (origin_month < first_month AND first_month <= last_month),
    CHECK (annual_low <= annual_central AND annual_central <= annual_high),
    PRIMARY KEY (run_id, series)
);

COMMENT ON TABLE model.forecast_eval IS 'Demand forecast evaluation per run (CN-71): every rolling-origin forecast scored, series x method x origin x h; training ends before the target';
COMMENT ON TABLE model.forecast_metric IS 'Demand forecast accuracy per run: MAE, RMSE, MAPE, bias (F - D) and MASE per series x method x h; selected = the method the rule picked';
COMMENT ON TABLE model.forecast_design_year IS 'Design-year monthly forecasts per run (Aug 2018 - Jul 2019) for every method; selected = the central path';
COMMENT ON TABLE model.forecast_summary IS 'One row per series and run: selected method, annual design-year demand with the CN-70 error band, growth multipliers g and design kg (read by Phase 8)';

-- ---- Phase 8 step 13: network inputs (CN-75), written by `hubnet inputs` ----
-- One set of rows per run; the hub model reads the latest PASS inputs run (CN-61). route_option is
-- spec Sec. 5; the four companion tables keep every input number traceable to a stored row.

CREATE TABLE IF NOT EXISTS model.network_input (
    run_id                 bigint            PRIMARY KEY REFERENCES model.run (run_id),
    freight_run_id         bigint            NOT NULL REFERENCES model.run (run_id),
    transit_run_id         bigint            NOT NULL REFERENCES model.run (run_id),
    forecast_run_id        bigint            NOT NULL REFERENCES model.run (run_id),
    volume                 double precision  NOT NULL CHECK (volume > 0),
    growth_case            text              NOT NULL CHECK (growth_case IN ('low', 'central', 'high')),
    threshold_share        double precision  NOT NULL CHECK (threshold_share >= 0 AND threshold_share < 1),
    l_max_km               double precision  NOT NULL CHECK (l_max_km > 0),
    rho                    double precision  NOT NULL CHECK (rho >= 1),
    rent_brl_m2_month      double precision  NOT NULL CHECK (rent_brl_m2_month > 0),
    truck_payload_kg       double precision  NOT NULL CHECK (truck_payload_kg > 0),
    load_factor            double precision  NOT NULL CHECK (load_factor > 0 AND load_factor <= 1),
    min_trips_per_year     double precision  NOT NULL CHECK (min_trips_per_year > 0),
    handling_per_parcel    double precision  NOT NULL CHECK (handling_per_parcel > 0),
    first_mile_per_parcel  double precision  NOT NULL CHECK (first_mile_per_parcel > 0),
    n_commodities          integer           NOT NULL CHECK (n_commodities > 0),
    n_hubs                 integer           NOT NULL CHECK (n_hubs > 0),
    n_routes               integer           NOT NULL CHECK (n_routes >= 0),
    n_routes_excluded      integer           NOT NULL CHECK (n_routes_excluded >= 0),
    design_shipments       double precision  NOT NULL CHECK (design_shipments > 0),
    design_billable_kg     double precision  NOT NULL CHECK (design_billable_kg > 0),
    m0_cost                double precision  NOT NULL CHECK (m0_cost > 0),
    observed_base_freight  double precision  NOT NULL CHECK (observed_base_freight > 0),
    n_checks               integer           NOT NULL CHECK (n_checks > 0),
    failed_checks          text,
    CHECK (run_id > freight_run_id AND run_id > transit_run_id AND run_id > forecast_run_id)
);

CREATE TABLE IF NOT EXISTS model.network_hub (
    run_id            bigint            NOT NULL REFERENCES model.run (run_id),
    hub_id            text              NOT NULL,
    size              text              NOT NULL CHECK (size IN ('S', 'L')),
    city              text              NOT NULL,
    state             character(2)      NOT NULL,
    region_code       text              NOT NULL,
    state_kg_share    double precision  NOT NULL CHECK (state_kg_share > 0 AND state_kg_share <= 1),
    area_m2           double precision  NOT NULL CHECK (area_m2 > 0),
    fixed_cost        double precision  NOT NULL CHECK (fixed_cost > 0),
    capacity_parcels  double precision  NOT NULL CHECK (capacity_parcels > 0),
    PRIMARY KEY (run_id, hub_id, size)
);

CREATE TABLE IF NOT EXISTS model.network_lane (
    run_id        bigint            NOT NULL REFERENCES model.run (run_id),
    origin_state  character(2)      NOT NULL,
    hub_id        text              NOT NULL,
    gc_km         double precision  NOT NULL CHECK (gc_km >= 0),
    road_km       double precision  NOT NULL CHECK (road_km >= 0),
    trip_cost     double precision  NOT NULL CHECK (trip_cost >= 0),
    PRIMARY KEY (run_id, origin_state, hub_id)
);

CREATE TABLE IF NOT EXISTS model.network_commodity (
    run_id                 bigint            NOT NULL REFERENCES model.run (run_id),
    flow_id                text              NOT NULL,
    origin_state           character(2)      NOT NULL,
    dest_cep3              character(3)      NOT NULL,
    dest_state             character(2)      NOT NULL,
    dest_region            text              NOT NULL,
    g                      double precision  NOT NULL CHECK (g > 0),
    base_shipments         double precision  NOT NULL CHECK (base_shipments > 0),
    base_billable_kg       double precision  NOT NULL CHECK (base_billable_kg > 0),
    base_actual_kg         double precision  NOT NULL CHECK (base_actual_kg > 0),
    base_freight_paid      double precision  NOT NULL CHECK (base_freight_paid >= 0),
    n                      double precision  NOT NULL CHECK (n > 0),
    w                      double precision  NOT NULL CHECK (w > 0),
    actual_kg              double precision  NOT NULL CHECK (actual_kg > 0),
    fallback               boolean           NOT NULL,
    handoff_imputed        boolean           NOT NULL,
    unseen_region_parcels  double precision  NOT NULL CHECK (unseen_region_parcels >= 0),
    PRIMARY KEY (run_id, flow_id),
    UNIQUE (run_id, origin_state, dest_cep3)
);

CREATE TABLE IF NOT EXISTS model.route_option (
    run_id         bigint            NOT NULL REFERENCES model.run (run_id),
    flow_id        text              NOT NULL,
    route          text              NOT NULL,
    hub_id         text,
    parcel_cost    double precision  NOT NULL CHECK (parcel_cost > 0),
    km_oh          double precision  CHECK (km_oh >= 0),
    km_hd          double precision  CHECK (km_hd >= 0),
    km_od          double precision  CHECK (km_od >= 0),
    tau_days       double precision  NOT NULL CHECK (tau_days >= 0),
    p_5            double precision  NOT NULL CHECK (p_5 BETWEEN 0 AND 1),
    p_7            double precision  NOT NULL CHECK (p_7 BETWEEN 0 AND 1),
    p_10           double precision  NOT NULL CHECK (p_10 BETWEEN 0 AND 1),
    p_14           double precision  NOT NULL CHECK (p_14 BETWEEN 0 AND 1),
    p_21           double precision  NOT NULL CHECK (p_21 BETWEEN 0 AND 1),
    in_range       boolean           NOT NULL,
    unseen_region  boolean           NOT NULL,
    CHECK ((route = 'direct') = (hub_id IS NULL)),
    CHECK (route = 'direct' OR route = hub_id),
    CHECK (p_5 <= p_7 AND p_7 <= p_10 AND p_10 <= p_14 AND p_14 <= p_21),
    PRIMARY KEY (run_id, flow_id, route),
    FOREIGN KEY (run_id, flow_id) REFERENCES model.network_commodity (run_id, flow_id)
);

COMMENT ON TABLE model.network_input IS 'One row per inputs run (CN-75): source freight / transit / forecast runs, settings, derived costs, counts, M0 vs observed freight, gate checks';
COMMENT ON TABLE model.network_hub IS 'Candidate hubs per inputs run and size: kg share, area, annual fixed cost F_s and capacity K_s (parcels/yr)';
COMMENT ON TABLE model.network_lane IS 'Linehaul lanes origin -> candidate hub per inputs run: great-circle and road km, ANTT trip cost T_oh';
COMMENT ON TABLE model.network_commodity IS 'Commodities (seller state x customer CEP3) per inputs run: base-year and design-year volumes, growth g, CN-73/74 flags';
COMMENT ON TABLE model.route_option IS 'Route options per inputs run (spec Sec. 5): direct and each allowed hub; parcel cost (C_dir or C_last), extra days tau, P(lead time <= D), range flag';
