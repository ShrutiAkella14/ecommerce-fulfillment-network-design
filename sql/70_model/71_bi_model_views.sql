-- 71_bi_model_views.sql
-- Phase 12, step 20b: the bi views over the model results, part 1 (scenarios). Power BI reads only bi.v_*.
-- Every view here joins model.final_run, so it shows only the frozen runs of config/final_runs.yaml (loaded by
-- `hubnet freeze`): before the first freeze the views are empty, and an older or failed run never appears.
-- Grain and keys: case_key = run_id|scenario_id|volume_level identifies one solved or unsolved scenario case;
-- the child views carry it for the Power BI relationships (many child rows to one v_scenario row).
-- Costs, hubs, routing and K29 / K30 exist only for Optimal / Feasible cases (the CN-82 status gate), so an
-- infeasible or not-applicable case shows its status and note, never a cost.

DROP VIEW IF EXISTS bi.v_final_run CASCADE;
CREATE VIEW bi.v_final_run AS
SELECT f.run_id, f.command, f.role, r.git_commit, r.hubnet_version, r.started_at, r.finished_at, r.status, r.note
FROM model.final_run f
JOIN model.run r USING (run_id);
COMMENT ON VIEW bi.v_final_run IS 'Phase 12: the frozen runs every bi model view reads (config/final_runs.yaml via hubnet freeze)';

DROP VIEW IF EXISTS bi.v_scenario CASCADE;
CREATE VIEW bi.v_scenario AS
WITH kpi AS (
    SELECT k.source_run_id, k.scenario_id, k.volume_level, k.mean_lead_days, k.tonne_km, k.avg_haul_km
    FROM model.scenario_kpi k
    JOIN model.final_run fk ON fk.run_id = k.run_id AND fk.command = 'kpis'
)
SELECT s.run_id || '|' || s.scenario_id || '|' || s.volume_level         AS case_key,
       s.run_id,
       s.scenario_id,
       split_part(s.scenario_id, '_', 1)                                 AS scenario_code,
       replace(substr(s.scenario_id, strpos(s.scenario_id, '_') + 1), '_', ' ') AS scenario_name,
       CASE f.command WHEN 'scenarios' THEN 'calibrated' WHEN 'no-speedup' THEN 'no further speed-up' END
                                                                         AS transit_case,
       s.volume_level,
       s.volume,
       s.model,
       s.comparator_id,
       s.change_key,
       s.change_value,
       s.value_class,
       s.status,
       s.status IN ('Optimal', 'Feasible')                               AS is_solved,
       s.total_cost, s.direct_cost, s.last_leg_cost, s.first_mile_handling_cost, s.linehaul_cost, s.fixed_cost,
       s.shipments, s.billable_kg, s.cost_per_shipment, s.cost_per_kg,
       s.n_hubs_s, s.n_hubs_l, s.n_hubs_s + s.n_hubs_l                   AS n_hubs,
       s.hub_vector, s.hub_share_shipments, s.hub_share_kg,
       s.service_5, s.service_7, s.service_10, s.service_14, s.service_21,
       s.delta_cost, s.delta_cost_pct,
       k.mean_lead_days                                                  AS k29_mean_lead_days,
       k.tonne_km                                                        AS k30_tonne_km,
       k.avg_haul_km                                                     AS k30_avg_haul_km,
       s.checks_passed,
       s.note
FROM model.scenario_summary s
JOIN model.final_run f ON f.run_id = s.run_id AND f.command IN ('scenarios', 'no-speedup')
LEFT JOIN kpi k ON (k.source_run_id, k.scenario_id, k.volume_level) = (s.run_id, s.scenario_id, s.volume_level);
COMMENT ON VIEW bi.v_scenario IS 'Phase 12: one row per scenario case of the frozen scenarios and no-speedup runs: status, cost and its five parts, hubs, service shares, K29 / K30 (solved cases only)';

DROP VIEW IF EXISTS bi.v_scenario_hub CASCADE;
CREATE VIEW bi.v_scenario_hub AS
SELECT h.run_id || '|' || h.scenario_id || '|' || h.volume_level AS case_key,
       h.run_id, h.scenario_id, h.volume_level, h.hub_id, h.size,
       h.fixed_cost, h.capacity_parcels, h.throughput_parcels, h.throughput_kg, h.utilization
FROM model.scenario_hub h
JOIN model.final_run f ON f.run_id = h.run_id AND f.command IN ('scenarios', 'no-speedup');
COMMENT ON VIEW bi.v_scenario_hub IS 'Phase 12: opened hubs per solved scenario case (size, fixed cost, capacity, throughput, utilization); relate hub_id to bi.v_dim_hub';

DROP VIEW IF EXISTS bi.v_scenario_linehaul CASCADE;
CREATE VIEW bi.v_scenario_linehaul AS
SELECT l.run_id || '|' || l.scenario_id || '|' || l.volume_level AS case_key,
       l.run_id, l.scenario_id, l.volume_level,
       l.origin_state, l.hub_id, l.origin_state || '>' || l.hub_id AS lane,
       l.trips, l.billable_kg, l.truck_fill, l.trip_cost, l.lane_cost,
       g.lat AS origin_lat, g.lng AS origin_lng, c.lat AS hub_lat, c.lng AS hub_lng
FROM model.scenario_linehaul l
JOIN model.final_run f ON f.run_id = l.run_id AND f.command IN ('scenarios', 'no-speedup')
LEFT JOIN core.origin_gateway g ON g.origin_state = l.origin_state
LEFT JOIN core.hub_candidate c ON c.hub_id = l.hub_id;
COMMENT ON VIEW bi.v_scenario_linehaul IS 'Phase 12: active linehaul lanes per solved scenario case (trips, kg, truck fill, cost) with gateway and hub coordinates for the map';

DROP VIEW IF EXISTS bi.v_scenario_routing CASCADE;
CREATE VIEW bi.v_scenario_routing AS
WITH commodity AS (
    SELECT c.flow_id, c.dest_state, c.dest_region
    FROM model.network_commodity c
    JOIN model.final_run fi ON fi.run_id = c.run_id AND fi.command = 'inputs'
)
SELECT r.run_id || '|' || r.scenario_id || '|' || r.volume_level AS case_key,
       r.run_id, r.scenario_id, r.volume_level,
       c.dest_state, c.dest_region,
       r.route,
       CASE WHEN r.route = 'direct' THEN 'direct' ELSE 'hub' END AS route_type,
       r.hub_id,
       count(*)              AS commodities,
       sum(r.shipments)      AS shipments,
       sum(r.billable_kg)    AS billable_kg,
       sum(r.parcel_cost)    AS parcel_cost
FROM model.scenario_flow r
JOIN model.final_run f ON f.run_id = r.run_id AND f.command IN ('scenarios', 'no-speedup')
JOIN commodity c ON c.flow_id = r.flow_id
GROUP BY r.run_id, r.scenario_id, r.volume_level, c.dest_state, c.dest_region, r.route, r.hub_id;
COMMENT ON VIEW bi.v_scenario_routing IS 'Phase 12: routing per solved scenario case by destination state and route (direct or a hub): shipments, kg and parcel-leg cost, summed over commodities';

-- Phase 12, step 20c: part 2 (sensitivity). point_key = run_id|sweep_id|point_no identifies one sweep grid point.
-- extra_cost_vs_s01 = total_cost - S01 total cost at the same volume (the frozen scenarios run); NULL for a point
-- at another volume (SW1 / DM1 below 100x) or an unsolved point. first_infeasible_value is the lowest unsolved
-- value of the same sweep line (run, sweep, value_2, D); is_ceiling flags a solved point within 1 point (0.01) of
-- it: the Phase 10 rule that such a point is "about the maximum", not an ordinary cost.
DROP VIEW IF EXISTS bi.v_sensitivity CASCADE;
CREATE VIEW bi.v_sensitivity AS
WITH base AS (
    SELECT s.volume, s.total_cost
    FROM model.scenario_summary s
    JOIN model.final_run fb ON fb.run_id = s.run_id AND fb.command = 'scenarios'
    WHERE s.scenario_id = 'S01_base' AND s.status IN ('Optimal', 'Feasible')
),
pts AS (
    SELECT p.*, f.command,
           min(p.value) FILTER (WHERE p.status NOT IN ('Optimal', 'Feasible'))
               OVER (PARTITION BY p.run_id, p.sweep_id, p.value_2, p.d_days) AS first_infeasible_value
    FROM model.sensitivity_point p
    JOIN model.final_run f ON f.run_id = p.run_id AND f.command IN ('sensitivity', 'no-speedup')
)
SELECT p.run_id || '|' || p.sweep_id || '|' || p.point_no                AS point_key,
       p.run_id, p.sweep_id, p.point_no, p.parameter, p.value, p.value_2, p.volume, p.model, p.d_days,
       CASE p.command WHEN 'sensitivity' THEN 'calibrated' WHEN 'no-speedup' THEN 'no further speed-up' END
                                                                         AS transit_case,
       p.status,
       p.status IN ('Optimal', 'Feasible')                               AS is_solved,
       p.total_cost, p.direct_cost, p.last_leg_cost, p.first_mile_handling_cost, p.linehaul_cost, p.fixed_cost,
       p.total_cost - b.total_cost                                       AS extra_cost_vs_s01,
       p.n_hubs_s, p.n_hubs_l, p.n_hubs_s + p.n_hubs_l                   AS n_hubs,
       p.hub_vector, p.hub_share_shipments, p.hub_share_kg,
       p.service_5, p.service_7, p.service_10, p.service_14, p.service_21,
       p.first_infeasible_value,
       coalesce(p.status IN ('Optimal', 'Feasible')
                AND p.first_infeasible_value - p.value <= 0.01 + 1e-9, false) AS is_ceiling,
       p.checks_passed,
       p.note
FROM pts p
LEFT JOIN base b ON b.volume = p.volume;
COMMENT ON VIEW bi.v_sensitivity IS 'Phase 12: every grid point of the frozen sweeps (SW1-SW9, DM1; SW9 also under no further speed-up): status, cost parts, extra cost vs S01, hubs, service; first infeasible target and the ceiling flag';

DROP VIEW IF EXISTS bi.v_switch_point CASCADE;
CREATE VIEW bi.v_switch_point AS
SELECT w.run_id || '|' || w.sweep_id || '|' || w.seq                    AS switch_key,
       w.run_id, w.sweep_id, w.seq,
       CASE f.command WHEN 'sensitivity' THEN 'calibrated' WHEN 'no-speedup' THEN 'no further speed-up' END
                                                                         AS transit_case,
       w.value_2, w.from_value, w.to_value,
       w.from_hubs, w.to_hubs,
       coalesce(array_length(string_to_array(nullif(w.from_hubs, ''), ','), 1), 0) AS from_n_hubs,
       coalesce(array_length(string_to_array(nullif(w.to_hubs, ''), ','), 1), 0)   AS to_n_hubs
FROM model.switch_point w
JOIN model.final_run f ON f.run_id = w.run_id AND f.command IN ('sensitivity', 'no-speedup');
COMMENT ON VIEW bi.v_switch_point IS 'Phase 12: where the opened-hub set changes between two solved neighbouring grid points of a frozen sweep (the switch lies between from_value and to_value)';

-- Phase 12, step 20d: part 3 (demand forecast, model validation, solution checks, assumptions).
-- value_class follows the spec tags: Observed (the data), Modeled (a fitted model scored on held-out data),
-- Forecast (the design-year path). The design-year band is the selected method's 3-month-ahead MAPE applied
-- to each month, the same +/- band_mape_pct that gives annual_low / annual_high in model.forecast_summary.
DROP VIEW IF EXISTS bi.v_forecast_line CASCADE;
CREATE VIEW bi.v_forecast_line AS
WITH sel AS (
    SELECT sm.run_id, sm.series, sm.method, sm.band_mape_pct
    FROM model.forecast_summary sm
    JOIN model.final_run fs ON fs.run_id = sm.run_id AND fs.command = 'forecast'
),
actual AS (
    SELECT month_start AS month, region_code AS series, shipments::double precision AS shipments
    FROM mart.demand_monthly_region
    UNION ALL
    SELECT month_start, 'ALL', sum(shipments)::double precision
    FROM mart.demand_monthly_region
    GROUP BY month_start
)
SELECT a.series, a.month, 'actual' AS line, 'Observed' AS value_class, NULL::text AS method,
       a.shipments, NULL::double precision AS shipments_low, NULL::double precision AS shipments_high
FROM actual a
UNION ALL
SELECT e.series, e.target_month, 'backtest, 1 month ahead', 'Modeled', e.method, e.forecast, NULL, NULL
FROM model.forecast_eval e
JOIN model.final_run f ON f.run_id = e.run_id AND f.command = 'forecast'
JOIN sel s ON (s.run_id, s.series, s.method) = (e.run_id, e.series, e.method)
WHERE e.h = 1
UNION ALL
SELECT d.series, d.month, 'design-year forecast', 'Forecast', d.method, d.forecast,
       d.forecast * (1 - s.band_mape_pct / 100), d.forecast * (1 + s.band_mape_pct / 100)
FROM model.forecast_design_year d
JOIN model.final_run f ON f.run_id = d.run_id AND f.command = 'forecast'
JOIN sel s ON (s.run_id, s.series, s.method) = (d.run_id, d.series, d.method);
COMMENT ON VIEW bi.v_forecast_line IS 'Phase 12: monthly shipments per region and ALL: actual (observed), the selected method''s 1-month-ahead backtest (modeled) and the design-year forecast with its band (forecast)';

DROP VIEW IF EXISTS bi.v_forecast_accuracy CASCADE;
CREATE VIEW bi.v_forecast_accuracy AS
SELECT m.run_id, m.series, m.method, m.h, m.n_pairs, m.mae, m.rmse, m.mape_pct, m.bias, m.mase,
       m.selected, m.method = 'naive' AS is_naive_baseline
FROM model.forecast_metric m
JOIN model.final_run f ON f.run_id = m.run_id AND f.command = 'forecast';
COMMENT ON VIEW bi.v_forecast_accuracy IS 'Phase 12: rolling-origin accuracy of every method per region and horizon (MASE < 1 beats the naive scale); selected = the method the rule picked';

DROP VIEW IF EXISTS bi.v_forecast_summary CASCADE;
CREATE VIEW bi.v_forecast_summary AS
SELECT sm.run_id, sm.series, sm.method, sm.mean_mase, sm.band_mape_pct, sm.first_month, sm.last_month,
       sm.annual_low, sm.annual_central, sm.annual_high, sm.base_year_shipments,
       sm.g_low, sm.g_central, sm.g_high, sm.design_kg_low, sm.design_kg_central, sm.design_kg_high
FROM model.forecast_summary sm
JOIN model.final_run f ON f.run_id = sm.run_id AND f.command = 'forecast';
COMMENT ON VIEW bi.v_forecast_summary IS 'Phase 12: per region and ALL, the selected method, the design-year demand band and the growth multipliers g used by the network model';

DROP VIEW IF EXISTS bi.v_freight_validation CASCADE;
CREATE VIEW bi.v_freight_validation AS
SELECT v.run_id, v.model, v.model = 'B0' AS is_baseline, v.group_key, v.group_value, v.n_parcels,
       v.share_of_spend_pct, v.mae AS mae_brl, v.total_error_pct, v.gated, v.passes
FROM model.freight_fit_eval v
JOIN model.final_run f ON f.run_id = v.run_id AND f.command = 'fit-freight';
COMMENT ON VIEW bi.v_freight_validation IS 'Phase 12: freight-paid model FM1 vs the baseline B0 on the holdout months: MAE (R$ per parcel) and total error, overall and by region / distance band; gated groups must pass';

DROP VIEW IF EXISTS bi.v_transit_validation CASCADE;
CREATE VIEW bi.v_transit_validation AS
SELECT v.run_id, v.model, v.model = 'T0' AS is_baseline, v.group_key, v.group_value, v.n_parcels, v.mae_days
FROM model.transit_fit_eval v
JOIN model.final_run f ON f.run_id = v.run_id AND f.command = 'fit-transit';
COMMENT ON VIEW bi.v_transit_validation IS 'Phase 12: transit-time model TM1 vs the baseline T0 on the holdout months: MAE in days, overall and by destination region';

DROP VIEW IF EXISTS bi.v_transit_calibration CASCADE;
CREATE VIEW bi.v_transit_calibration AS
SELECT c.run_id, c.group_key, c.group_value, c.d_days, c.n_parcels, c.share_pct,
       c.predicted_pct, c.observed_pct, c.diff_pp, c.gated, c.passes
FROM model.transit_calibration c
JOIN model.final_run f ON f.run_id = c.run_id AND f.command = 'fit-transit';
COMMENT ON VIEW bi.v_transit_calibration IS 'Phase 12: predicted vs observed share delivered within D days on the holdout months (percentage points), overall and by region';

DROP VIEW IF EXISTS bi.v_solution_check_summary CASCADE;
CREATE VIEW bi.v_solution_check_summary AS
SELECT c.run_id, f.command, c.case_kind,
       count(*)                                  AS n_checks,
       count(*) FILTER (WHERE c.passed)          AS n_passed,
       count(*) FILTER (WHERE NOT c.passed)      AS n_failed
FROM model.solution_check c
JOIN model.final_run f ON f.run_id = c.run_id
GROUP BY c.run_id, f.command, c.case_kind;
COMMENT ON VIEW bi.v_solution_check_summary IS 'Phase 12: identity, scenario, sweep and robustness checks of the frozen runs: how many ran and how many passed';

DROP VIEW IF EXISTS bi.v_assumption CASCADE;
CREATE VIEW bi.v_assumption AS
SELECT p.run_id, p.param_key, split_part(p.param_key, '.', 1) AS param_group, p.value, p.low, p.high, p.unit,
       p.class,
       CASE p.class WHEN 'ASM' THEN 'assumption' WHEN 'EXT' THEN 'external source' WHEN 'CFG' THEN 'run setting' END
                                                 AS class_name,
       p.source, p.is_pointer
FROM model.param_snapshot p
JOIN model.final_run f ON f.run_id = p.run_id AND f.command = 'inputs';
COMMENT ON VIEW bi.v_assumption IS 'Phase 12: the assumption ledger of the frozen inputs run: every parameter with its value, range, unit, class (ASM assumption / EXT external / CFG run setting) and source';
