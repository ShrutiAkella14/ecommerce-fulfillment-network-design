# KPI dictionary

Every KPI this project reports: what it measures, how it is calculated, its unit, and the exported column that holds
it. The last section lists common supply-chain KPIs that this data cannot support, and why they are left out.

Tags follow [business_problem.md](business_problem.md): [Observed] values come from the Olist data; [Modeled] from
a fitted and validated model; [Scenario] from a network-model case. `tests/unit/test_docs_scenarios.py` checks
that every `table.column` named here exists in the export, and recomputes the model KPI formulas on the exported
rows: cost parts add up to total cost; cost per shipment, cost per kg, change against the comparator, average haul
and hub utilization match their formulas.

Definitions of shipment, lane, flow, base year and D days are in the
[data dictionary](data_dictionary.md#key-definitions).

## Observed KPIs [Observed]

| KPI | Definition | Unit | Column |
|---|---|---|---|
| Demand shipments | Shipments of orders not canceled or unavailable, by purchase month; shipped-but-undelivered orders count | count | `mart_demand_monthly_region.shipments`, `mart_demand_monthly_state.shipments` |
| Demand growth | Shipments against the previous month and against the same month a year earlier (from Jan 2018) | % | `mart_demand_monthly_region.shipments_mom_pct`, `mart_demand_monthly_region.shipments_yoy_pct` |
| Delivered shipments | Delivered shipments in the base year, by lane | count | `mart_lane_state_base_year.shipments` |
| Freight paid | Freight charged to customers on those shipments, as paid | R$ | `mart_lane_state_base_year.freight_paid` |
| Freight per shipment | Freight paid ÷ delivered shipments | R$ | from `mart_lane_state_base_year.freight_paid` and `mart_lane_state_base_year.shipments` |
| Freight per kg | Freight of shipments with a known weight ÷ their actual kg | R$/kg | `mart_lane_state_base_year.freight_per_kg` |
| Freight share of item value | Freight paid ÷ item value × 100 | % | `mart_lane_state_base_year.freight_pct_value` |
| Spend share and Pareto | A lane's share of all freight paid, its rank, and the running total from the costliest lane | %, rank | `mart_lane_state_base_year.spend_share_pct`, `mart_lane_state_base_year.spend_rank`, `mart_lane_state_base_year.cum_spend_share_pct` |
| Purchase-to-delivery days | Median and 90th percentile, single-seller shipments with valid dates | days | `mart_lane_state_base_year.median_total_days`, `mart_lane_state_base_year.p90_total_days` |
| Carrier transit days | Carrier handoff to delivery, median and 90th percentile | days | `mart_lane_state_base_year.median_transit_days`, `mart_lane_state_base_year.p90_transit_days` |
| Late rate | Share of single-seller shipments delivered after the promised date (calendar dates) | % | `mart_lane_state_base_year.late_rate_pct` |
| Mean days late | Average days past the promised date, late shipments only | days | `mart_lane_state_base_year.mean_days_late` |
| On-time rate by month | Share of delivered orders on or before the promised date, by customer region; `censored_flag` marks months the data ends too early to complete | % | `mart_service_monthly_region.on_time_pct`, `mart_service_monthly_region.censored_flag` |
| Seller dispatch on time | Share of shipments handed to the carrier by the seller's shipping limit date | % | `mart_seller_dispatch.dispatch_on_time_pct` |
| Late deliveries by cause | Late shipments that followed a late dispatch, and those that followed an on-time one | count | `mart_seller_dispatch.late_after_late_dispatch`, `mart_seller_dispatch.late_after_on_time_dispatch` |
| Review score by lateness | Mean review score and share of 1–2 star reviews in each lateness band | score, % | `mart_late_vs_review.mean_score`, `mart_late_vs_review.pct_1_2_star` |
| Supply concentration | Share of base-year kg by seller state or seller, and the running total | % | `mart_origin_concentration.kg_share_pct`, `mart_origin_concentration.cum_kg_share_pct` |
| Freight by distance and weight | Median freight and freight per billable kg in each distance × weight band | R$, R$/kg | `mart_freight_band.median_freight`, `mart_freight_band.freight_per_billable_kg` |

## Network-model KPIs [Modeled] and [Scenario]

These come from each solved case. At 1×, S00, S01 and the forecast-band cases S02 and S03 are [Modeled]; every
shock and every 100× result is [Scenario] (`model_scenario_summary.value_class`). Costs are per year.

| KPI | Definition | Unit | Column |
|---|---|---|---|
| Total cost | Direct freight + last leg from hubs + first mile and hub handling + truck linehaul + hub fixed cost | R$ | `model_scenario_summary.total_cost` |
| Cost parts | The five parts above, one column each | R$ | `model_scenario_summary.direct_cost`, `model_scenario_summary.last_leg_cost`, `model_scenario_summary.first_mile_handling_cost`, `model_scenario_summary.linehaul_cost`, `model_scenario_summary.fixed_cost` |
| Cost per shipment | Total cost ÷ shipments | R$ | `model_scenario_summary.cost_per_shipment` |
| Cost per kg | Total cost ÷ billable kg | R$/kg | `model_scenario_summary.cost_per_kg` |
| Change against comparator | Total cost − the comparator's total cost; and that change ÷ the comparator's total cost | R$; fraction | `model_scenario_summary.delta_cost`, `model_scenario_summary.delta_cost_pct` |
| Hubs opened | Number of small and large hubs, and which ones | count, list | `model_scenario_summary.n_hubs_s`, `model_scenario_summary.n_hubs_l`, `model_scenario_summary.hub_vector` |
| Hub share | Share of shipments, and of billable kg, routed through a hub | fraction | `model_scenario_summary.hub_share_shipments`, `model_scenario_summary.hub_share_kg` |
| Service within D days | Expected share of shipments delivered within D days of purchase: Σ shipments × p(D) ÷ Σ shipments, with p(D) from the [transit model](transit_model.md) for the route each flow uses | fraction | `model_scenario_summary.service_10` (also `service_5`, `service_7`, `service_14`, `service_21`) |
| Mean delivery days | Modeled mean purchase-to-delivery days, weighted by shipments | days | `model_scenario_kpi.mean_lead_days` |
| Tonne-km and average haul | Σ actual kg × route km ÷ 1,000; average haul = tonne-km × 1,000 ÷ actual kg. A hub route counts linehaul plus hub-to-customer km; the first mile is not counted | t·km, km | `model_scenario_kpi.tonne_km`, `model_scenario_kpi.avg_haul_km` |
| Hub throughput and use | Parcels and kg through each open hub; use = parcels ÷ capacity | parcels, kg, fraction | `model_scenario_hub.throughput_parcels`, `model_scenario_hub.throughput_kg`, `model_scenario_hub.utilization` |
| Truck trips and fill | Trips a year on each active lane; fill = kg ÷ (trips × truck payload) | trips, fraction | `model_scenario_linehaul.trips`, `model_scenario_linehaul.truck_fill` |
| Switch point | The two neighbouring grid values between which the set of open hubs changes | grid value | `model_switch_point.from_value`, `model_switch_point.to_value` |
| Highest deliverable share | The highest service floor the model can still meet for a given D: the last solved value of the SW9 frontier | fraction | `model_sensitivity_point.value`, `model_sensitivity_point.status` |

## Accuracy KPIs [Modeled]

| KPI | Definition | Unit | Column |
|---|---|---|---|
| Forecast MAE, MAPE, bias | Mean absolute error, mean absolute percentage error, and mean of forecast − actual on held-out months | shipments, % | `model_forecast_metric.mae`, `model_forecast_metric.mape_pct`, `model_forecast_metric.bias` |
| Forecast MASE | MAE ÷ the in-sample MAE of the naive method; below 1 beats naive | ratio | `model_forecast_metric.mase` |
| Freight error | Mean absolute error per parcel on the holdout months, and total error as % of spend | R$, % | `model_freight_fit_eval.mae`, `model_freight_fit_eval.total_error_pct` |
| Transit error | Mean absolute error per parcel on the holdout months | days | `model_transit_fit_eval.mae_days` |
| Transit calibration | Predicted minus observed share delivered within D days | points | `model_transit_calibration.diff_pp` |

How each is used to choose and gate a model is in [forecasting.md](forecasting.md),
[freight_model.md](freight_model.md) and [transit_model.md](transit_model.md).

## Not reported, and why

| KPI | Why it is not reported |
|---|---|
| OTIF (on time, in full) | Olist has no ordered-versus-shipped quantities, so "in full" cannot be measured. The on-time part is reported as the late and on-time rates. |
| Fill rate, unmet demand | The network model must serve every flow (direct is always allowed), so both would be 100% and 0 by construction. |
| Stockout rate, inventory turns, safety stock, reorder point | There is no inventory, stock-level or replenishment data. |
| Supplier on-time delivery | There are no purchase orders from sellers' suppliers. Seller dispatch on time is the closest measure and is reported. |
| Purchase price variance | There are no purchase prices or contracts. |
| Emissions | No sourced emission factors for this freight mix; left out rather than estimated. |
