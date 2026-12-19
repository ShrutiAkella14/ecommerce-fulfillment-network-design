# Data dictionary

This page defines the units the project works in and every table published in `outputs/tables/`. The exported
tables are the project's results; the database tables they come from are described in
[architecture.md](architecture.md). Each table's source, row count and columns below match
`outputs/run_manifest.json`, and a test checks that they stay in step.

## Key definitions

| Term | Definition |
|---|---|
| Order | One customer purchase (`order_id`). |
| Shipment | One seller's part of one order (order × seller): the parcel flow that freight is charged on. An order with two sellers is two shipments. |
| Delivered shipment | A shipment whose order reached the customer (`order_status` = delivered) with a delivery date. |
| Lane | Seller state × customer state. |
| CEP3 | The first three digits of a Brazilian postcode (CEP): the destination zone used by the network model. |
| Commodity / flow | Seller state × customer CEP3: the unit the network model routes (`flow_id`, e.g. `BA_014`). |
| Macro-region | IBGE's five regions: N (North), NE (Northeast), CO (Centre-West), SE (Southeast), S (South). |
| Analysis window | Jan 2017 – Jul 2018: complete months used by every time-based analysis. |
| Base year | Aug 2017 – Jul 2018: the last 12 complete months. |
| Design year | Aug 2018 – Jul 2019: the base year grown by the regional demand forecast. |
| Billable kg | The larger of actual weight and cubic weight (length × width × height in cm ÷ 6,000). |
| Hub | A candidate cross-dock city, `H_` + state code (e.g. `H_SP` São Paulo), in size `S` or `L`. |
| Route | How a commodity travels: `direct`, or through a hub (`H_xx`). |
| Volume level | `observed`: design-year volume (1×). `scaled`: every flow × 100, a hypothetical scenario. |
| D days | A delivery-time limit (5, 7, 10, 14 or 21 days); `service_D` / `p_D` = share of parcels delivered within D days of purchase. |

**Units.** Money is in Brazilian reais (R$). Observed money in `mart_*` tables is as paid; model costs are per year,
with prices set as in the [assumptions ledger](assumptions_ledger.md#price-basis). Weights in kg, distances in km,
times in days. Columns ending in `_pct` are percent (0–100), except `delta_cost_pct`, which is a
fraction. Shares (`share`, `hub_share_*`, `service_*`, `p_*`, `utilization`, `truck_fill`) are fractions (0–1).

## Source data

The nine Olist files are described, with their checksums, in [data/README.md](../data/README.md). The project uses
orders, order items, products, sellers, customers and geolocation (postcode coordinates) for the analysis; payments
only to confirm that `freight_value` is the freight the customer paid; reviews only to relate lateness to review
scores. Product names, descriptions, review text and payment methods are not used.

## Columns that appear in many tables

| Column | Meaning |
|---|---|
| `run_id` | The model run that produced the row; every exported run is listed in `model_run.csv` and `config/final_runs.yaml`. |
| `status` | Solve outcome: `Optimal` (proven), `Feasible` (time limit reached, gap reported), `Infeasible`, `NotSolved`, `Error`, or `NotApplicable` (a case that does not exist, such as closing the busiest hub when no hub is open). Only `Optimal` and `Feasible` rows carry costs. |
| `sol_status`, `mip_gap`, `solve_seconds` | Raw solver status code, relative optimality gap, and solve time. |
| `scenario_id`, `comparator_id` | Scenario code and name (e.g. `S04_parcel_rate_up_20`) and the case it is compared with. |
| `total_cost` | Annual network cost = `direct_cost` + `last_leg_cost` + `first_mile_handling_cost` + `linehaul_cost` + `fixed_cost`. |
| `n_hubs_s`, `n_hubs_l`, `hub_vector` | Number of small and large hubs opened, and the list of opened hubs as `hub_id:size`. |
| `checks_passed` | All post-solve identity checks passed for this case. |
| `month_start` | First day of the purchase month. |

## Published tables

Tables not exported: the one-row-per-shipment model frame (not an aggregate), the lane exception view (its rows are in
the lane table), and rows of model runs that are not in the frozen list.

### Observed aggregates (marts)

#### `mart_demand_monthly_region.csv`

Source `mart.demand_monthly_region` · 95 rows · grain: purchase month × customer macro-region, Jan 2017 – Jul 2018 [Observed].

Demand counts orders that were not canceled or unavailable. `shipments_mom_pct` / `shipments_yoy_pct`: change vs the previous month / the same month a year earlier, in percent (empty where that month is missing).

Columns: `month_start`, `region_code`, `shipments`, `orders`, `items`, `kg`, `item_value`, `freight_paid`, `shipments_mom_pct`, `shipments_yoy_pct`

#### `mart_demand_monthly_state.csv`

Source `mart.demand_monthly_state` · 513 rows · grain: purchase month × customer state, Jan 2017 – Jul 2018 [Observed].

Same measures as the region table, by state.

Columns: `month_start`, `state`, `region_code`, `shipments`, `orders`, `items`, `kg`, `item_value`, `freight_paid`, `shipments_mom_pct`, `shipments_yoy_pct`

#### `mart_lane_state_base_year.csv`

Source `mart.lane_state_base_year` · 379 rows · grain: seller state × customer state, base year Aug 2017 – Jul 2018, delivered shipments [Observed].

`freight_paid` is what customers paid, not carrier cost. `spend_rank` / `spend_share_pct` / `cum_spend_share_pct`: rank and share of all freight spend. `median_km`: median great-circle km between seller and customer postcode centroids. Day columns use `timed_shipments` (single-seller orders with clean timestamps). `late_rate_pct`: delivered after the promised date.

Columns: `origin_state`, `dest_state`, `origin_region`, `dest_region`, `same_state`, `shipments`, `kg`, `billable_kg`, `item_value`, `freight_paid`, `freight_per_kg`, `freight_pct_value`, `spend_rank`, `spend_share_pct`, `cum_spend_share_pct`, `median_km`, `timed_shipments`, `median_total_days`, `p90_total_days`, `median_transit_days`, `p90_transit_days`, `late_rate_pct`, `mean_days_late`

#### `mart_service_monthly_region.csv`

Source `mart.service_monthly_region` · 95 rows · grain: purchase month × customer macro-region [Observed].

`on_time_pct`: delivered on or before the promised date, in percent. `censored_flag`: an order bought on the month's last day and taking the 95th-percentile lead time would arrive after the data ends, so the month's service figures are incomplete.

Columns: `month_start`, `region_code`, `demand_orders`, `delivered_orders`, `undelivered_orders`, `on_time_pct`, `median_total_days`, `p90_total_days`, `mean_days_late`, `censored_flag`

#### `mart_seller_dispatch.csv`

Source `mart.seller_dispatch` · 310 rows · grain: seller state × purchase month, single-seller orders [Observed].

`dispatch_on_time_pct`: handed to the carrier by the seller's shipping-limit date. `late_after_late_dispatch` / `late_after_on_time_dispatch`: late deliveries split by whether dispatch was late.

Columns: `origin_state`, `month_start`, `shipments_measured`, `dispatch_on_time_pct`, `median_handoff_days`, `median_transit_days`, `delivered_shipments`, `late_shipments`, `late_after_late_dispatch`, `late_after_on_time_dispatch`

#### `mart_late_vs_review.csv`

Source `mart.late_vs_review` · 7 rows · grain: lateness band (days before or after the promised date) [Observed].

One review per order (the dataset has duplicates; the latest is kept). `pct_1_2_star` and `pct_5_star` in percent.

Columns: `band_order`, `lateness_band`, `orders`, `mean_score`, `pct_1_2_star`, `pct_5_star`

#### `mart_origin_concentration.csv`

Source `mart.origin_concentration` · 2,534 rows · grain: `level` = `state` (one row per seller state) or `seller` (one row per seller, keyed by Olist's anonymised seller ID), base year [Observed].

`kg_share_pct` and `cum_kg_share_pct` in percent, cumulative in descending order of kg. `kg_decile` is filled for sellers only.

Columns: `level`, `origin_key`, `origin_state`, `shipments`, `kg`, `kg_share_pct`, `cum_kg_share_pct`, `kg_rank`, `kg_decile`

#### `mart_freight_band.csv`

Source `mart.freight_band` · 48 rows · grain: distance band × billable-weight band, base year [Observed].

Bands: 8 distance bands from 0–100 km to 3000+ km and 6 weight bands from <0.5 kg to 10+ kg. Billable kg = the larger of actual and cubic weight (dimensions ÷ 6,000).

Columns: `distance_band_order`, `distance_band`, `weight_band_order`, `weight_band`, `shipments`, `same_state_pct`, `median_km`, `median_billable_kg`, `median_freight`, `mean_freight`, `freight_per_billable_kg`

#### `mart_od_flow_base_year.csv`

Source `mart.od_flow_base_year` · 5,675 rows · grain: seller state × customer 3-digit postcode (CEP3), base year: the network model's input flows [Observed].

`flow_id` = seller state + CEP3, e.g. `BA_014`. Totals equal the base-year delivered shipments included in flows (check C03).

Columns: `flow_id`, `origin_state`, `dest_cep3`, `dest_state`, `dest_region`, `shipments`, `actual_kg`, `billable_kg`, `freight_paid`, `item_value`

### Runs and parameters

#### `model_run.csv`

Source `model.run` · 9 rows · grain: one row per frozen model run (the 9 runs of config/final_runs.yaml).

`status` is PASS for every exported run; `git_commit` is the code version that produced it.

Columns: `run_id`, `command`, `git_commit`, `hubnet_version`, `status`, `note`

#### `model_param_snapshot.csv`

Source `model.param_snapshot` · 241 rows · grain: parameter × run, for the network-model runs.

Every parameter value a run used. `class`: `EXT` external sourced value, `ASM` analyst assumption, `CFG` run setting. `low` / `high` are the test range; `is_pointer` marks values read from a reference table.

Columns: `run_id`, `param_key`, `value`, `low`, `high`, `unit`, `class`, `source`, `is_pointer`

### Freight model (run 116)

#### `model_freight_fit.csv`

Source `model.freight_fit` · 1 rows · grain: one row: the freight-model run [Modeled].

Fit window, settings, holdout months and the pass/fail of gates (a)–(c). See [freight_model.md](freight_model.md).

Columns: `run_id`, `fit_first_month`, `fit_last_month`, `window_months`, `n_parcels`, `n_below_min_freight`, `weight_col`, `min_freight`, `distance_floor_km`, `distance_knots_km`, `base_month`, `r2_log`, `design_level_factor`, `level_first_month`, `level_last_month`, `holdout_first_month`, `holdout_last_month`, `gate_a_pass`, `gate_b_pass`, `gate_c_pass`

#### `model_freight_fit_coef.csv`

Source `model.freight_fit_coef` · 17 rows · grain: model term [Modeled].

Coefficients of the log-log freight model FM1: estimate, standard error, t and p.

Columns: `run_id`, `term`, `estimate`, `std_error`, `t_value`, `p_value`

#### `model_freight_fit_eval.csv`

Source `model.freight_fit_eval` · 17 rows · grain: model (`B0` baseline, `FM1`) × group (all, origin region, destination region, distance band) [Modeled].

Holdout errors: `mae` in R$ per parcel, `total_error_pct` = error of the summed freight in percent; `gated` / `passes`: whether the row is an acceptance gate and whether it passed.

Columns: `run_id`, `model`, `group_key`, `group_value`, `n_parcels`, `share_of_spend_pct`, `mae`, `total_error_pct`, `gated`, `passes`

#### `model_freight_fit_range.csv`

Source `model.freight_fit_range` · 2 rows · grain: same-state flag.

Distance range of the fitted data; hub legs outside it are flagged, not priced.

Columns: `run_id`, `same_state`, `n_parcels`, `min_km`, `max_km`

### Transit model (run 117)

#### `model_transit_fit.csv`

Source `model.transit_fit` · 1 rows · grain: one row: the transit-model run [Modeled].

Fit window, trend factor `trend_phi`, design-year shift and gates (a)–(c). See [transit_model.md](transit_model.md).

Columns: `run_id`, `fit_first_month`, `fit_last_month`, `window_months`, `n_parcels`, `distance_floor_km`, `min_transit_days`, `base_month`, `r2_log`, `trend_phi`, `design_shift`, `resid_month`, `n_resid`, `holdout_first_month`, `holdout_last_month`, `gate_a_pass`, `gate_b_pass`, `gate_c_pass`

#### `model_transit_fit_coef.csv`

Source `model.transit_fit_coef` · 12 rows · grain: model term [Modeled].

Coefficients of the log-linear transit model TM1.

Columns: `run_id`, `term`, `estimate`, `std_error`, `t_value`, `p_value`

#### `model_transit_fit_eval.csv`

Source `model.transit_fit_eval` · 12 rows · grain: model (`T0` baseline, `TM1`) × group [Modeled].

Holdout `mae_days`: mean absolute error of median days.

Columns: `run_id`, `model`, `group_key`, `group_value`, `n_parcels`, `mae_days`

#### `model_transit_calibration.csv`

Source `model.transit_calibration` · 30 rows · grain: group (all, destination region) × D days [Modeled].

Predicted vs observed percent of parcels delivered within D days; `diff_pp` in percentage points.

Columns: `run_id`, `group_key`, `group_value`, `d_days`, `n_parcels`, `share_pct`, `predicted_pct`, `observed_pct`, `diff_pp`, `gated`, `passes`

#### `model_transit_fit_range.csv`

Source `model.transit_fit_range` · 2 rows · grain: same-state flag.

Distance range of the fitted data.

Columns: `run_id`, `same_state`, `n_parcels`, `min_km`, `max_km`

#### `model_transit_resid.csv`

Source `model.transit_resid` · 6,023 rows · grain: one sorted residual per row.

Log-scale residuals of the design month: the empirical distribution behind P(lead time ≤ D).

Columns: `run_id`, `rank`, `resid`

### Demand forecast (run 191)

#### `model_forecast_eval.csv`

Source `model.forecast_eval` · 432 rows · grain: series (ALL and 5 regions) × method × forecast origin × horizon h [Modeled].

Every rolling-origin forecast scored; training always ends before the target month. `scale` is the in-sample naive error that MASE divides by; `alpha` / `beta` the smoothing parameters fitted at that origin. See [forecasting.md](forecasting.md).

Columns: `run_id`, `series`, `method`, `origin_month`, `target_month`, `h`, `train_last_month`, `actual`, `forecast`, `error`, `scale`, `alpha`, `beta`

#### `model_forecast_metric.csv`

Source `model.forecast_metric` · 72 rows · grain: series × method × horizon [Modeled].

MAE, RMSE, MAPE (percent), bias (forecast − actual) and MASE over the matched pairs; `selected` marks the method the rule picked.

Columns: `run_id`, `series`, `method`, `h`, `n_pairs`, `mae`, `rmse`, `mape_pct`, `bias`, `mase`, `selected`

#### `model_forecast_design_year.csv`

Source `model.forecast_design_year` · 288 rows · grain: series × method × month, Aug 2018 – Jul 2019 [Forecast].

Monthly design-year shipments per method; `selected` = the central path.

Columns: `run_id`, `series`, `method`, `month`, `h`, `forecast`, `selected`

#### `model_forecast_summary.csv`

Source `model.forecast_summary` · 6 rows · grain: series [Forecast].

Selected method, annual design-year shipments (low / central / high), growth multipliers `g_*` = design year ÷ base year, and design kg.

Columns: `run_id`, `series`, `method`, `mean_mase`, `band_mape_pct`, `alpha`, `beta`, `origin_month`, `first_month`, `last_month`, `annual_low`, `annual_central`, `annual_high`, `base_year_shipments`, `g_low`, `g_central`, `g_high`, `base_year_kg`, `kg_per_shipment`, `design_kg_low`, `design_kg_central`, `design_kg_high`

### Network-model inputs (run 883)

#### `model_network_input.csv`

Source `model.network_input` · 1 rows · grain: one row: the inputs run.

Source runs, settings, derived unit costs, counts, and the all-direct cost `m0_cost` against observed freight.

Columns: `run_id`, `freight_run_id`, `transit_run_id`, `forecast_run_id`, `volume`, `growth_case`, `threshold_share`, `l_max_km`, `rho`, `rent_brl_m2_month`, `truck_payload_kg`, `load_factor`, `min_trips_per_year`, `handling_per_parcel`, `first_mile_per_parcel`, `n_commodities`, `n_hubs`, `n_routes`, `n_routes_excluded`, `design_shipments`, `design_billable_kg`, `m0_cost`, `observed_base_freight`, `n_checks`, `failed_checks`

#### `model_network_hub.csv`

Source `model.network_hub` · 36 rows · grain: candidate hub × size (`S`, `L`).

`fixed_cost` in R$ per year; `capacity_parcels` per year; `state_kg_share` as a fraction.

Columns: `run_id`, `hub_id`, `size`, `city`, `state`, `region_code`, `state_kg_share`, `area_m2`, `fixed_cost`, `capacity_parcels`

#### `model_network_lane.csv`

Source `model.network_lane` · 378 rows · grain: seller state (origin gateway) × candidate hub.

`gc_km` great-circle and `road_km` (× circuity) distances; `trip_cost` in R$ per truck trip (ANTT tariff).

Columns: `run_id`, `origin_state`, `hub_id`, `gc_km`, `road_km`, `trip_cost`

#### `model_network_commodity.csv`

Source `model.network_commodity` · 5,675 rows · grain: commodity = seller state × CEP3 (same keys as the flow mart).

Base-year volumes, regional growth `g`, design-year shipments `n` and billable kg `w` at observed volume; `fallback`, `handoff_imputed`, `unseen_region_parcels`: data-gap flags.

Columns: `run_id`, `flow_id`, `origin_state`, `dest_cep3`, `dest_state`, `dest_region`, `g`, `base_shipments`, `base_billable_kg`, `base_actual_kg`, `base_freight_paid`, `n`, `w`, `actual_kg`, `fallback`, `handoff_imputed`, `unseen_region_parcels`

#### `model_route_option.csv`

Source `model.route_option` · 31,467 rows · grain: commodity × route (`direct` or a hub `H_xx`).

`parcel_cost` in R$ per year (the direct or last-leg parcel cost); `km_oh` / `km_hd` / `km_od`: origin–hub, hub–destination, origin–destination km; `tau_days` extra days via the hub; `p_5` … `p_21`: probability the total lead time is within that many days; `in_range`: the hub legs lie inside the fitted distance range (true for every exported option).

Columns: `run_id`, `flow_id`, `route`, `hub_id`, `parcel_cost`, `km_oh`, `km_hd`, `km_od`, `tau_days`, `p_5`, `p_7`, `p_10`, `p_14`, `p_21`, `in_range`, `unseen_region`

### Scenario and sensitivity results

#### `model_scenario_summary.csv`

Source `model.scenario_summary` · 26 rows · grain: scenario × volume level (`observed` = 1×, `scaled` = 100×), runs 615 and 858.

`value_class`: `Modeled` at observed volume, `Scenario` at 100×. Cost columns (R$ per year) and KPIs are empty unless `status` is `Optimal` or `Feasible`. `delta_cost` vs the `comparator_id` case; `delta_cost_pct` is a fraction. `hub_share_*` and `service_D` (share within D days) are fractions. `hub_vector` lists opened hubs as `hub_id:size`.

Columns: `run_id`, `scenario_id`, `volume_level`, `volume`, `model`, `comparator_id`, `change_key`, `change_value`, `value_class`, `status`, `sol_status`, `mip_gap`, `solve_seconds`, `total_cost`, `direct_cost`, `last_leg_cost`, `first_mile_handling_cost`, `linehaul_cost`, `fixed_cost`, `shipments`, `billable_kg`, `cost_per_shipment`, `cost_per_kg`, `n_hubs_s`, `n_hubs_l`, `hub_vector`, `hub_share_shipments`, `hub_share_kg`, `service_5`, `service_7`, `service_10`, `service_14`, `service_21`, `delta_cost`, `delta_cost_pct`, `checks_passed`, `note`

#### `model_scenario_hub.csv`

Source `model.scenario_hub` · 67 rows · grain: opened hub per scenario case.

`throughput_parcels` per year and `utilization` = throughput ÷ capacity (fraction).

Columns: `run_id`, `scenario_id`, `volume_level`, `hub_id`, `size`, `fixed_cost`, `capacity_parcels`, `throughput_parcels`, `throughput_kg`, `utilization`

#### `model_scenario_flow.csv`

Source `model.scenario_flow` · 142,111 rows · grain: commodity × route used, per scenario case.

`share` of the commodity on that route (> 0), with its shipments, billable kg and parcel-leg cost.

Columns: `run_id`, `scenario_id`, `volume_level`, `flow_id`, `route`, `hub_id`, `share`, `shipments`, `billable_kg`, `parcel_cost`

#### `model_scenario_linehaul.csv`

Source `model.scenario_linehaul` · 140 rows · grain: active truck lane per scenario case.

`trips` per year; `truck_fill` = kg ÷ (trips × payload), a fraction capped at the 0.70 load factor; `lane_cost` = trips × `trip_cost`.

Columns: `run_id`, `scenario_id`, `volume_level`, `origin_state`, `hub_id`, `trips`, `billable_kg`, `truck_fill`, `trip_cost`, `lane_cost`

#### `model_scenario_kpi.csv`

Source `model.scenario_kpi` · 25 rows · grain: solved scenario case (run 908 over runs 615 and 858).

K29 `mean_lead_days` (shipment-weighted purchase-to-delivery days) and K30 `tonne_km` and `avg_haul_km`.

Columns: `run_id`, `source_run_id`, `scenario_id`, `volume_level`, `shipments`, `actual_kg`, `mean_lead_days`, `tonne_km`, `avg_haul_km`

#### `model_sensitivity_point.csv`

Source `model.sensitivity_point` · 158 rows · grain: sweep × grid point, runs 614, 616 and 858.

`parameter` and `value` (and `value_2` for the 2-D map DM1 and the SW9 day limit `d_days`). Same status rule and columns as the scenario summary: metrics empty unless solved.

Columns: `run_id`, `sweep_id`, `point_no`, `parameter`, `value`, `value_2`, `volume`, `model`, `d_days`, `status`, `sol_status`, `mip_gap`, `solve_seconds`, `total_cost`, `direct_cost`, `last_leg_cost`, `first_mile_handling_cost`, `linehaul_cost`, `fixed_cost`, `n_hubs_s`, `n_hubs_l`, `hub_vector`, `hub_share_shipments`, `hub_share_kg`, `service_5`, `service_7`, `service_10`, `service_14`, `service_21`, `checks_passed`, `note`

#### `model_switch_point.csv`

Source `model.switch_point` · 58 rows · grain: sweep × change point.

Where the opened hub set changes between two neighbouring grid values: `from_value` → `to_value`, `from_hubs` → `to_hubs`.

Columns: `run_id`, `sweep_id`, `seq`, `value_2`, `from_value`, `to_value`, `from_hubs`, `to_hubs`

#### `model_solution_check.csv`

Source `model.solution_check` · 1,691 rows · grain: solved case × check.

Post-solve identity checks (objective = cost parts, shares sum to 1, capacity, no flow via closed hubs or inactive lanes, trips, integrality, service floor, all-closed = M0) and robustness checks; `passed` is true on every exported row.

Columns: `run_id`, `case_kind`, `case_id`, `check_name`, `passed`, `detail`
