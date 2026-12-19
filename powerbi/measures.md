# Power BI measures — reconciliation with SQL

Phase 12 (spec §21 step 20). The dashboard's 8 headline numbers are DAX measures over the `bi` views. Each one was
checked against the same number computed in SQL from the same view with the same filters (2026-12-15, Power BI
Desktop 2.160.1233.0, Import mode, login `hubnet_bi`). The values in the table below are also checked by
`tests/unit/test_powerbi_measures.py` against the committed export in `outputs/tables`, so this page cannot drift
from the published results.

The report pages use 10 more measures (section "Page measures" below), checked the same way, and the two explorer
pages added in Phase 12b use 7 more (section "Explorer measures"). The Power BI project
`powerbi/hubnet_dashboard.pbip` defines exactly the 25 measures on this page, plus one calculated table and one
calculated column, with the DAX shown here: `tests/unit/test_powerbi_project.py` compares the model files
(`hubnet_dashboard.SemanticModel/definition`) with this page, so a measure, calculated table or calculated column
can't be changed or added in Power BI without this page being updated.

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

## Explorer measures (Phase 12b)

Two pages let the reader pick the case instead of reading a fixed one:

- **Network design** has a slicer on `bi v_scenario[scenario_id]` (one case at a time, default `S01_base`; the page
  keeps its filters `volume_level = scaled` and `transit_case = calibrated`). The title, a one-line summary and a
  waterfall of the five cost parts follow the selected case. An unsolved case (S06 at observed volume is
  `NotApplicable`) shows "not solved" and no cost.
- **Sensitivity explorer** has a slicer on the calculated column `Input` (plain names for the sweep parameters,
  sweeps SW1–SW8). A line chart shows total cost and a column chart the number of hubs at each tested value; a table
  lists every point with its solver status; a text box states over which range the recommended hubs stay optimal.
  Unsolved points are left blank, never shown as a cost, and the line is drawn straight between points (no curve
  that would suggest values between them were solved).

A slicer was chosen over drill-through: a drill-through sets a filter on the target page but cannot move that page's
slicer, so the two clash and the page goes empty.

| # | Measure | Class | Power BI | Filter context on the page | Source (outputs/tables) |
|---|---|---|---|---|---|
| P11 | Cost part (R$ M) | Scenario | 88.40 | Network design, S04_parcel_rate_up_20, waterfall bar "Last leg from hub" | model_scenario_summary: run 615, S04_parcel_rate_up_20, scaled, last_leg_cost / 1e6 |
| P12 | Cost part (R$ M) | Scenario | 206.33 | Network design, S04_parcel_rate_up_20, waterfall "Total" | model_scenario_summary: run 615, S04_parcel_rate_up_20, scaled, total_cost / 1e6 |
| P13 | Sweep cost (R$ M) | Scenario | 206.33 | Sensitivity explorer, Parcel carrier rates, tested value 1.2 | model_sensitivity_point: SW5 run 616, value 1.2, total_cost / 1e6 |
| P14 | Sweep hubs | Scenario | 3 | Sensitivity explorer, Hub rent, tested value 2.25 | model_sensitivity_point: SW2 run 616, value 2.25, n_hubs_s + n_hubs_l |

P12 and P13 are the same model answer reached two ways: S04 raises parcel carrier rates 20 %, which is the SW5 point
at 1.2. For every solved case of run 615 the five cost parts add up to `total_cost`, so the waterfall's total bar
equals the case total.

**Where the recommendation holds.** `Stable range` finds the tested values at which the solved model opens exactly
the S01 hubs (`hub_vector = 'H_BA:S,H_MG:S,H_RJ:S,H_SP:S'`: São Paulo, Rio de Janeiro, Belo Horizonte, Salvador,
all small) and reports their lowest and highest value, or says the values are not one unbroken range. The text box
shows, for each input:

| Sweep | Input | Holds from | to | Optimal at | Tested |
|---|---|---|---|---|---|
| SW1 | Volume (× design-year volume) | 75 | 100 | 2 | 10 |
| SW2 | Hub rent (× base) | 0.75 | 2 | 6 | 12 |
| SW3 | Truck trip cost (× base) | 0.75 | 1.75 | 5 | 7 |
| SW4 | Truck load factor (share of capacity used) | 0.4 | 0.9 | 6 | 6 |
| SW5 | Parcel carrier rates (× base) | 0.7 | 1.1 | 5 | 9 |
| SW6 | Truck departures per week | 2 | 5 | 3 | 5 |
| SW7 | First mile + hub handling cost (× base) | 0.5 | 2 | 7 | 7 |
| SW8 | Road circuity (road km ÷ straight-line km) | 1.1 | 1.5 | 5 | 5 |

Each range is unbroken. Where it stops at the end of the tested grid (SW4, SW7, SW8, and SW1 at 100×) the hubs
may stay optimal beyond it; that was not tested. `parcel_cost_multiplier` is labelled "First mile + hub handling
cost", not parcel rates: it scales the first-mile and hub handling cost, while `parcel_freight_multiplier` scales the
carrier rates.

Home table `bi v_scenario`:

```dax
Case title =
"Network design at 100× volume: " & SELECTEDVALUE ( 'bi v_scenario'[scenario_id], "select one scenario" ) & " [Scenario]"

Case summary =
VAR n = COUNTROWS ( 'bi v_scenario' )
VAR sid = SELECTEDVALUE ( 'bi v_scenario'[scenario_id] )
VAR st = SELECTEDVALUE ( 'bi v_scenario'[status] )
VAR cmp = SELECTEDVALUE ( 'bi v_scenario'[comparator_id] )
RETURN
    SWITCH (
        TRUE (),
        n <> 1, "Select one scenario case",
        NOT ( st IN { "Optimal", "Feasible" } ), sid & ": not solved (" & st & "), so no cost is shown",
        sid & ": R$ " & FORMAT ( [Total cost (R$ M)], "0.00" ) & " M a year, "
            & FORMAT ( SUM ( 'bi v_scenario'[n_hubs] ), "0" ) & " hubs, "
            & FORMAT ( SUM ( 'bi v_scenario'[hub_share_shipments] ), "0.0%" ) & " of parcels via a hub, "
            & FORMAT ( SUM ( 'bi v_scenario'[k29_mean_lead_days] ), "0.00" ) & " mean delivery days"
            & IF ( ISBLANK ( cmp ), "", "; " & FORMAT ( [Change vs comparator (R$ M)], "+0.00;-0.00" ) & " M vs " & cmp )
    )
```

Home table `Cost part` (the calculated table below; one waterfall bar per row of it):

```dax
Cost part (R$ M) =
VAR one = COUNTROWS ( 'bi v_scenario' ) = 1
VAR solved = SELECTEDVALUE ( 'bi v_scenario'[status] ) IN { "Optimal", "Feasible" }
VAR part = SELECTEDVALUE ( 'Cost part'[Part] )
VAR v =
    SWITCH (
        part,
        "Direct parcels", SUM ( 'bi v_scenario'[direct_cost] ),
        "Last leg from hub", SUM ( 'bi v_scenario'[last_leg_cost] ),
        "First-mile handling", SUM ( 'bi v_scenario'[first_mile_handling_cost] ),
        "Linehaul trucks", SUM ( 'bi v_scenario'[linehaul_cost] ),
        "Hub fixed cost", SUM ( 'bi v_scenario'[fixed_cost] ),
        SUM ( 'bi v_scenario'[total_cost] )
    )
RETURN
    IF ( one && solved, DIVIDE ( v, 1e6 ) )
```

Home table `bi v_sensitivity`:

```dax
Sweep cost (R$ M) =
VAR one = HASONEVALUE ( 'bi v_sensitivity'[point_key] )
VAR solved = SELECTEDVALUE ( 'bi v_sensitivity'[is_solved] )
RETURN IF ( one && solved, DIVIDE ( SUM ( 'bi v_sensitivity'[total_cost] ), 1e6 ) )

Sweep hubs =
VAR one = HASONEVALUE ( 'bi v_sensitivity'[point_key] )
VAR solved = SELECTEDVALUE ( 'bi v_sensitivity'[is_solved] )
RETURN IF ( one && solved, SUM ( 'bi v_sensitivity'[n_hubs] ) )

Sweep title =
VAR p = SELECTEDVALUE ( 'bi v_sensitivity'[Input] )
RETURN IF ( ISBLANK ( p ), "Sensitivity explorer: select one input", "Sensitivity explorer: total cost and hubs as " & p & " changes [Scenario]" )

Stable range =
VAR basevec =
    CALCULATE (
        SELECTEDVALUE ( 'bi v_scenario'[hub_vector] ),
        'bi v_scenario'[scenario_code] = "S01",
        'bi v_scenario'[volume_level] = "scaled",
        'bi v_scenario'[transit_case] = "calibrated"
    )
VAR p = SELECTEDVALUE ( 'bi v_sensitivity'[Input] )
VAR pts = COUNTROWS ( 'bi v_sensitivity' )
VAR same =
    FILTER ( 'bi v_sensitivity', 'bi v_sensitivity'[is_solved] && 'bi v_sensitivity'[hub_vector] = basevec )
VAR nIn = COUNTROWS ( same )
VAR lo = MINX ( same, 'bi v_sensitivity'[value] )
VAR hi = MAXX ( same, 'bi v_sensitivity'[value] )
VAR nSpan = COUNTROWS ( FILTER ( 'bi v_sensitivity', 'bi v_sensitivity'[value] >= lo && 'bi v_sensitivity'[value] <= hi ) )
RETURN
    SWITCH (
        TRUE (),
        ISBLANK ( p ), "Select one input",
        nIn = 0, "The recommended hubs are optimal at none of the " & pts & " tested values of " & p,
        nIn <> nSpan, "The recommended hubs are optimal at " & nIn & " of " & pts & " tested values of " & p & ", but not in one unbroken range",
        "The recommended hubs (SP, RJ, BH, Salvador) stay optimal for " & p & " from " & FORMAT ( lo, "General Number" ) & " to " & FORMAT ( hi, "General Number" ) & ": " & nIn & " of " & pts & " tested values"
    )
```

The guards follow the earlier pattern: a measure gives a number only for one solved case or one solved grid point,
so a total row or an unsolved point is blank, not a summed or infeasible cost. `Stable range` compares the sweep's
`hub_vector` with S01's from `bi v_scenario`; the two views write it the same way (`hub_id:size`, sorted).

### Calculated table and column

These are the only two objects in the model not read from a `bi` view. Neither holds a result: the table lists the
five cost parts in waterfall order (no relationships; the measure picks the part), and the column gives each sweep
parameter a readable name.

Calculated table `Cost part` (column `Part` sorted by `Order`):

```dax-calc
Cost part =
DATATABLE ( "Part", STRING, "Order", INTEGER, { { "Direct parcels", 1 }, { "Last leg from hub", 2 }, { "First-mile handling", 3 }, { "Linehaul trucks", 4 }, { "Hub fixed cost", 5 } } )
```

Calculated column `Input` in table `bi v_sensitivity`:

```dax-calc
Input =
SWITCH (
    'bi v_sensitivity'[parameter],
    "volume", "Volume (× design-year volume)",
    "hub_fixed_cost_multiplier", "Hub rent (× base)",
    "trip_cost_multiplier", "Truck trip cost (× base)",
    "linehaul.load_factor", "Truck load factor (share of capacity used)",
    "parcel_freight_multiplier", "Parcel carrier rates (× base)",
    "network.departures_per_week", "Truck departures per week",
    "parcel_cost_multiplier", "First mile + hub handling cost (× base)",
    "linehaul.circuity", "Road circuity (road km ÷ straight-line km)",
    'bi v_sensitivity'[parameter]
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

-- page measures P1-P3, P4-P5, P6-P7, P8, P9-P10
SELECT sum(shipments), sum(freight_paid) / 1e6, sum(freight_paid) / sum(shipments) FROM bi.v_lane_performance;
SELECT scenario_code, total_cost / 1e6, delta_cost / 1e6 FROM bi.v_scenario
 WHERE scenario_code IN ('S04', 'S06') AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT transit_case, max(value) FROM bi.v_sensitivity
 WHERE sweep_id = 'SW9' AND is_ceiling AND d_days = 10 GROUP BY transit_case;
SELECT shipments FROM bi.v_forecast_line WHERE series = 'ALL' AND line = 'actual' AND month = '2017-11-01';
SELECT mase, mape_pct FROM bi.v_forecast_accuracy WHERE series = 'ALL' AND method = 'ses' AND h = 1;

-- explorer measures P11-P12 (the five parts must add up to the total), P13-P14
SELECT direct_cost / 1e6, last_leg_cost / 1e6, first_mile_handling_cost / 1e6, linehaul_cost / 1e6,
       fixed_cost / 1e6, total_cost / 1e6
  FROM bi.v_scenario WHERE scenario_code = 'S04' AND volume_level = 'scaled' AND transit_case = 'calibrated';
SELECT sweep_id, value, total_cost / 1e6, n_hubs FROM bi.v_sensitivity
 WHERE (sweep_id, value) IN (('SW5', 1.2), ('SW2', 2.25));

-- where the recommendation holds: per sweep, the solved points that open exactly the S01 hubs
SELECT p.sweep_id, min(p.value), max(p.value), count(*),
       (SELECT count(*) FROM bi.v_sensitivity q WHERE q.sweep_id = p.sweep_id)
  FROM bi.v_sensitivity p
  JOIN bi.v_scenario s ON s.scenario_code = 'S01' AND s.volume_level = 'scaled' AND s.transit_case = 'calibrated'
 WHERE p.sweep_id BETWEEN 'SW1' AND 'SW8' AND p.is_solved AND p.hub_vector = s.hub_vector
 GROUP BY p.sweep_id ORDER BY p.sweep_id;
```

## Notes
- The 100× results are a **hypothetical scenario**, not an observed outcome: they show what the network design
  model recommends if volume were 100 times the observed base year.
- Number formats (R$ M with 2 decimals, percentages) are set in Power BI; the stored values are unrounded.
- The report is saved as a Power BI project (`hubnet_dashboard.pbip`): pages, visuals, measures and queries are
  text files in git. The imported data (`.pbi/cache.abf`) and local settings are git-ignored, and so is any `.pbix`,
  because both hold the imported data. To open it: build the database, then open the `.pbip` in Power BI Desktop
  and refresh with the read-only login `hubnet_bi`.
