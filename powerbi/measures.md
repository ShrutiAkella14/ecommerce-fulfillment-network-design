# Power BI measures — reconciliation with SQL

Phase 12 (spec §21 step 20). The dashboard's 8 headline numbers are DAX measures over the `bi` views. Each one was
checked against the same number computed in SQL from the same view with the same filters (2026-12-15, Power BI
Desktop 2.160.1233.0, Import mode, login `hubnet_bi`). The values in the table below are also checked by
`tests/unit/test_powerbi_measures.py` against the committed export in `outputs/tables`, so this page cannot drift
from the published results.

The report pages use 10 more measures (section "Page measures" below), checked the same way. The Power BI project
`powerbi/hubnet_dashboard.pbip` defines exactly the 18 measures on this page, with the DAX shown here:
`tests/unit/test_powerbi_project.py` compares the model files (`hubnet_dashboard.SemanticModel/definition`) with
this page, so a measure can't be changed or added in Power BI without this page being updated.

Classes (spec tags): **Scenario** = hypothetical 100× volume (`volume_level = 'scaled'`), model run 615 with the
calibrated transit times (616 / 858 for the service sweeps); **Modeled** = a fitted model scored on held-out data;
**Observed** = the Olist base year as recorded.

## Reconciled values

| # | Measure | Class | Power BI | SQL | Source (outputs/tables) |
|---|---|---|---|---|---|
| 1 | S01 base cost at 100x (R$ M) | Scenario | 175.28 | 175.275113 | model_scenario_summary: run 615, S01_base, scaled, total_cost / 1e6 |
| 2 | S00 direct-only cost at 100x (R$ M) | Scenario | 187.82 | 187.817079 | model_scenario_summary: run 615, S00_status_quo, scaled, total_cost / 1e6 |
| 3 | Hub saving at 100x (R$ M) | Scenario | 12.54 | 12.541966 | #2 − #1 |
| 4 | Hub saving at 100x (%) | Scenario | 0.07 | 0.066778 | (#2 − #1) / #2 |
| 5 | Hub share of shipments at 100x | Scenario | 0.49 | 0.494721 | model_scenario_summary: run 615, S01_base, scaled, hub_share_shipments |
| 6 | Hubs opened at 100x | Scenario | 4 | 4 | model_scenario_summary: run 615, S01_base, scaled, n_hubs_s + n_hubs_l |
| 7 | Mean delivery days at 100x (K29) | Scenario | 9.02 | 9.021072 | model_scenario_kpi: source run 615, S01_base, scaled, mean_lead_days |
| 8 | Freight model MAE (R$ per parcel) | Modeled | 6.94 | 6.942 | model_freight_fit_eval: FM1, group_key = all, mae |

Each SQL filter matched exactly one row (`S01 = 1, S00 = 1, FM1/all = 1`), so `SUM` in the DAX returns that row's
value.

## DAX

Home table `bi v_scenario` (measures 1–7):

```dax
S01 base cost at 100x (R$ M) =
CALCULATE (
    SUM ( 'bi v_scenario'[total_cost] ),
    'bi v_scenario'[scenario_code] = "S01",
    'bi v_scenario'[volume_level] = "scaled",
    'bi v_scenario'[transit_case] = "calibrated"
) / 1e6

S00 direct-only cost at 100x (R$ M) =
CALCULATE (
    SUM ( 'bi v_scenario'[total_cost] ),
    'bi v_scenario'[scenario_code] = "S00",
    'bi v_scenario'[volume_level] = "scaled",
    'bi v_scenario'[transit_case] = "calibrated"
) / 1e6

Hub saving at 100x (R$ M) =
[S00 direct-only cost at 100x (R$ M)] - [S01 base cost at 100x (R$ M)]

Hub saving at 100x (%) =
DIVIDE ( [Hub saving at 100x (R$ M)], [S00 direct-only cost at 100x (R$ M)] )

Hub share of shipments at 100x =
CALCULATE (
    SUM ( 'bi v_scenario'[hub_share_shipments] ),
    'bi v_scenario'[scenario_code] = "S01",
    'bi v_scenario'[volume_level] = "scaled",
    'bi v_scenario'[transit_case] = "calibrated"
)

Hubs opened at 100x =
CALCULATE (
    SUM ( 'bi v_scenario'[n_hubs] ),
    'bi v_scenario'[scenario_code] = "S01",
    'bi v_scenario'[volume_level] = "scaled",
    'bi v_scenario'[transit_case] = "calibrated"
)

Mean delivery days at 100x (K29) =
CALCULATE (
    SUM ( 'bi v_scenario'[k29_mean_lead_days] ),
    'bi v_scenario'[scenario_code] = "S01",
    'bi v_scenario'[volume_level] = "scaled",
    'bi v_scenario'[transit_case] = "calibrated"
)
```

Home table `bi v_freight_validation` (measure 8):

```dax
Freight model MAE (R$ per parcel) =
CALCULATE (
    SUM ( 'bi v_freight_validation'[mae_brl] ),
    'bi v_freight_validation'[model] = "FM1",
    'bi v_freight_validation'[group_key] = "all"
)
```

## Page measures

The other measures used on the report pages. Each value is the one shown on the page for the named filter context
(set by the visual, its filters or a slicer), checked against `outputs/tables`.

| # | Measure | Class | Power BI | Filter context on the page | Source (outputs/tables) |
|---|---|---|---|---|---|
| P1 | Observed shipments | Observed | 73102 | Current network card (all 379 lanes) | mart_lane_state_base_year: sum of shipments |
| P2 | Observed freight paid (R$ M) | Observed | 1.66 | Current network card | mart_lane_state_base_year: sum of freight_paid / 1e6 |
| P3 | Observed freight per shipment (R$) | Observed | 22.66 | Current network card | mart_lane_state_base_year: sum of freight_paid / sum of shipments |
| P4 | Total cost (R$ M) | Scenario | 206.33 | S04 parcel rate up 20, scaled, calibrated | model_scenario_summary: run 615, S04_parcel_rate_up_20, scaled, total_cost / 1e6 |
| P5 | Change vs comparator (R$ M) | Scenario | 3.20 | S06 busiest hub down vs S01, scaled, calibrated | model_scenario_summary: run 615, S06_busiest_hub_down, scaled, delta_cost / 1e6 |
| P6 | Max share deliverable | Scenario | 0.77 | within 10 days, calibrated | model_sensitivity_point: SW9 run 616, d = 10, highest solved target 0.01 below the first infeasible one |
| P7 | Max share deliverable | Scenario | 0.75 | within 10 days, no further speed-up | model_sensitivity_point: SW9 run 858, d = 10, same rule |
| P8 | Shipments (one series) | Observed | 7518 | region ALL, line actual, Nov 2017 (the peak) | mart_demand_monthly_region: sum of shipments over the five regions, 2017-11 |
| P9 | MASE (one series) | Modeled | 0.51 | region ALL, method ses, h = 1 | model_forecast_metric: run 191, ALL, ses, h = 1, mase |
| P10 | MAPE % (one series) | Modeled | 6.56 | region ALL, method ses, h = 1 | model_forecast_metric: run 191, ALL, ses, h = 1, mape_pct |

`Observed shipments (label)` is display text only: the card visual could not format 73,102 without abbreviating it
to "73K", so the card shows `FORMAT([Observed shipments], "#,0")`.

The three "(one series)" measures are guarded: they return a value only when one region (series) is in the filter
context. With no region selected the visual goes blank instead of adding ALL and the five regions together.

Home table `bi v_scenario`:

```dax
Total cost (R$ M) =
DIVIDE ( SUM ( 'bi v_scenario'[total_cost] ), 1e6 )

Change vs comparator (R$ M) =
DIVIDE ( SUM ( 'bi v_scenario'[delta_cost] ), 1e6 )
```

Home table `bi v_lane_performance`:

```dax
Observed shipments =
SUM ( 'bi v_lane_performance'[shipments] )

Observed freight paid (R$ M) =
DIVIDE ( SUM ( 'bi v_lane_performance'[freight_paid] ), 1e6 )

Observed freight per shipment (R$) =
DIVIDE (
    SUM ( 'bi v_lane_performance'[freight_paid] ),
    SUM ( 'bi v_lane_performance'[shipments] )
)

Observed shipments (label) =
FORMAT ( [Observed shipments], "#,0" )
```

Home table `bi v_sensitivity`:

```dax
Max share deliverable =
CALCULATE (
    MAX ( 'bi v_sensitivity'[value] ),
    'bi v_sensitivity'[sweep_id] = "SW9",
    'bi v_sensitivity'[is_ceiling] = TRUE ()
)
```

Home table `bi v_forecast_line`:

```dax
Shipments (one series) =
IF ( HASONEVALUE ( 'bi v_forecast_line'[series] ), SUM ( 'bi v_forecast_line'[shipments] ) )
```

Home table `bi v_forecast_accuracy`:

```dax
MASE (one series) =
IF ( HASONEVALUE ( 'bi v_forecast_summary'[series] ), SUM ( 'bi v_forecast_accuracy'[mase] ) )

MAPE % (one series) =
IF ( HASONEVALUE ( 'bi v_forecast_summary'[series] ), SUM ( 'bi v_forecast_accuracy'[mape_pct] ) )
```

## SQL used for the check (read-only, any login that can read `bi`)

```sql
-- row counts: each must be 1
SELECT count(*) FROM bi.v_scenario
 WHERE scenario_code = 'S01' AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT count(*) FROM bi.v_scenario
 WHERE scenario_code = 'S00' AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT count(*) FROM bi.v_freight_validation WHERE model = 'FM1' AND group_key = 'all';

-- measures 1, 5, 6, 7 (S01) and 2 (S00); 3 and 4 follow from 1 and 2
SELECT total_cost / 1e6, hub_share_shipments, n_hubs, k29_mean_lead_days
  FROM bi.v_scenario
 WHERE scenario_code = 'S01' AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT total_cost / 1e6 FROM bi.v_scenario
 WHERE scenario_code = 'S00' AND volume_level = 'scaled' AND transit_case = 'calibrated';

-- measure 8
SELECT mae_brl FROM bi.v_freight_validation WHERE model = 'FM1' AND group_key = 'all';

-- page measures P1-P3, P4-P5, P6-P7, P8, P9-P10
SELECT sum(shipments), sum(freight_paid) / 1e6, sum(freight_paid) / sum(shipments) FROM bi.v_lane_performance;
SELECT scenario_code, total_cost / 1e6, delta_cost / 1e6 FROM bi.v_scenario
 WHERE scenario_code IN ('S04', 'S06') AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT transit_case, max(value) FROM bi.v_sensitivity
 WHERE sweep_id = 'SW9' AND is_ceiling AND d_days = 10 GROUP BY transit_case;
SELECT shipments FROM bi.v_forecast_line WHERE series = 'ALL' AND line = 'actual' AND month = '2017-11-01';
SELECT mase, mape_pct FROM bi.v_forecast_accuracy WHERE series = 'ALL' AND method = 'ses' AND h = 1;
```

## Notes
- The 100× results are a **hypothetical scenario**, not an observed outcome: they show what the network design
  model recommends if volume were 100 times the observed base year.
- Number formats (R$ M with 2 decimals, percentages) are set in Power BI; the stored values are unrounded.
- The report is saved as a Power BI project (`hubnet_dashboard.pbip`): pages, visuals, measures and queries are
  text files in git. The imported data (`.pbi/cache.abf`) and local settings are git-ignored, and so is any `.pbix`,
  because both hold the imported data. To open it: build the database, then open the `.pbip` in Power BI Desktop
  and refresh with the read-only login `hubnet_bi`.
