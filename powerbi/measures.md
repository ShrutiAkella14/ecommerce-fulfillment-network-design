# Power BI measures — reconciliation with SQL

Phase 12 (spec §21 step 20). The dashboard's 8 headline numbers are DAX measures over the `bi` views. Each one was
checked against the same number computed in SQL from the same view with the same filters (2026-12-15, Power BI
Desktop 2.160.1233.0, Import mode, login `hubnet_bi`). The values in the table below are also checked by
`tests/unit/test_powerbi_measures.py` against the committed export in `outputs/tables`, so this page cannot drift
from the published results.

Classes (spec tags): **Scenario** = hypothetical 100× volume (`volume_level = 'scaled'`), model run 615 with the
calibrated transit times; **Modeled** = a fitted model scored on held-out data.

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
```

## Notes
- The 100× results are a **hypothetical scenario**, not an observed outcome: they show what the network design
  model recommends if volume were 100 times the observed base year.
- Number formats (R$ M with 2 decimals, percentages) are set in Power BI; the stored values are unrounded.
