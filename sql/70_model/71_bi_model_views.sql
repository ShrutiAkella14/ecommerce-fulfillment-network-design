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
