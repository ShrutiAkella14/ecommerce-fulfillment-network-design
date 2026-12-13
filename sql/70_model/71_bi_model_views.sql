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
