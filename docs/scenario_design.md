# Scenario design

**At design-year volume no hub pays: allowed to open hubs, the model still ships every flow direct, at
R$ 1.88 M a year. At 100× that volume, four small hubs (São Paulo, Rio de Janeiro, Belo Horizonte,
Salvador) cut modeled cost by R$ 12.54 M (6.7%) and carry 49.5% of shipments.** This page
explains how each case was built, what it changes and what it found. The 100× results are hypothetical [Scenario]:
a method applied to Olist's 2016–2018 public data, not advice about Olist's network today.

Every table here is rebuilt from `config/` and `outputs/tables` by `tests/unit/test_docs_scenarios.py`, so the page
cannot drift from the published results.

## Three models

| Model | What it does |
|---|---|
| M0 | Status quo: every flow ships direct by parcel carrier at the [freight model](freight_model.md)'s price. Evaluated, not optimised. |
| M1 | Lowest total cost: each flow goes direct or through one hub; hubs, sizes and truck lanes are chosen together. |
| M2 | M1 plus a service floor: at least a set share of shipments delivered within D days. |

Hub route cost = first mile to the origin gateway + hub handling + truck linehaul to the hub + parcel last leg from
the hub, plus the hub's fixed cost. The full formulation is in [model_formulation.md](model_formulation.md).

## How a scenario is built

- **One change at a time.** Each scenario names a comparator and changes exactly one factor against it
  (`config/scenarios.yaml`, checked when the file is loaded). A cost change can therefore be read as the effect of
  that one factor.
- **Two volume levels.** Every scenario runs at 1× (design-year volume: the base year grown by the central
  forecast) and at 100×. 100 = 2 × 50, where 50× is the smallest volume in sweep SW1 at which M1 opens a hub. The
  level was fixed on Dec 3, 2026, before any stress scenario was run. 100× rows are always [Scenario].
- **Only proven optima are reported.** HiGHS, one thread, seed 42, relative gap 0.01% (CN-80). A case without a
  solution keeps its row and status but shows no cost. S06 at 1× is `NotApplicable`: S01 opens no hub there, so
  there is no busiest hub to close.
- **Checks.** Each solved case is checked: the cost parts add up to the objective; each flow's shares add up to
  one; no flow uses a closed hub or an unused truck lane; hub capacity and the adoption limit hold; trucks carry
  the kg and active lanes meet the minimum trips; open/close decisions are whole numbers; and M2 meets its service
  floor. With every hub closed, M1 must equal M0. All 179 of 179 checks of run 615 pass.
- **Robustness.** S01 was solved again with route pruning at its loosest settings (hub-to-customer limit 1,500 km,
  detour ratio 2.2) and with every state's top city as a candidate (threshold 0%). The hubs stayed the same and
  cost stayed within 0.5%; the largest difference was −0.404% (pruning, 100×).

## The scenarios

| Scenario | Model | Compared with | The one change |
|---|---|---|---|
| S00_status_quo | M0 | — | none: every flow ships direct |
| S01_base | M1 | S00_status_quo | hubs allowed |
| S02_demand_low | M1 | S01_base | demand growth at the low end of the forecast band |
| S03_demand_high | M1 | S01_base | demand growth at the high end of the forecast band |
| S04_parcel_rate_up_20 | M1 | S01_base | parcel freight (direct and last leg) × 1.2 |
| S05_linehaul_rate_up_20 | M1 | S01_base | truck trip cost × 1.2 |
| S06_busiest_hub_down | M1 | S01_base | the S01 hub with the highest throughput closed, other S01 hubs held |
| S07_partial_adoption_50 | M1 | S01_base | at most 50% of each flow may use a hub |
| S08_service_target | M2 | S01_base | 5 points more shipments within 10 days than S01 |
| S09_frequency_daily | M1 | S01_base | 5 truck departures a week (every working day) |

S08's target (+5 points within 10 days) was set from the observed promise and lead-time distributions. S09's
five departures a week is every working day (22 working days a month). Both were recorded on Dec 3, 2026
(Phase 9).

## Results

| Scenario | 1×: cost, R$ M | Change | 100×: cost, R$ M | Change | Hubs | Shipments via a hub | Within 10 days |
|---|---|---|---|---|---|---|---|
| S00_status_quo | 1.88 | — | 187.82 | — | 0 | 0.0% | 69.0% |
| S01_base | 1.88 | +0.00 | 175.28 | −12.54 | 4 | 49.5% | 70.7% |
| S02_demand_low | 1.67 | −0.21 | 156.78 | −18.50 | 4 | 50.7% | 70.6% |
| S03_demand_high | 2.09 | +0.21 | 193.81 | +18.53 | 4 | 48.5% | 70.8% |
| S04_parcel_rate_up_20 | 2.25 | +0.38 | 206.33 | +31.06 | 5 | 58.7% | 71.2% |
| S05_linehaul_rate_up_20 | 1.88 | +0.00 | 176.85 | +1.58 | 4 | 47.3% | 70.7% |
| S06_busiest_hub_down | NotApplicable | — | 178.47 | +3.20 | 3 | 25.3% | 70.6% |
| S07_partial_adoption_50 | 1.88 | +0.00 | 186.48 | +11.20 | 2 | 9.4% | 69.7% |
| S08_service_target | 23.54 | +21.67 | 195.96 | +20.68 | 11 | 51.7% | 75.7% |
| S09_frequency_daily | 1.88 | +0.00 | 179.62 | +4.34 | 4 | 47.7% | 71.6% |

Cost is per year ([price basis](assumptions_ledger.md#price-basis)). "Change" is against the comparator: S00 for S01, S01 for the others. Hubs,
shipments via a hub and the 10-day share are for the 100× case.

What the cases show:

- **Q1, today's volume.** M1 opens no hub at 1×: S01 costs the same as S00. Forcing service up at that volume is
  very expensive. S08 at 1× costs R$ 23.54 M, 12.5× the all-direct cost: its seven hubs (R$ 11.26 M) and the
  minimum truck trips on their lanes (R$ 10.68 M) cost far more than the flows they carry. The busiest hub runs at
  0.4% of capacity.
- **Q3, the 100× network.** Four small hubs. São Paulo does most of the work (1.99 million parcels a year,
  66% of a small hub's capacity). Cost per shipment is R$ 23.54 instead of R$ 25.22.
- **Q4, shocks.**
  - **Demand.** The low and high ends of the forecast band (S02, S03) keep the same four hubs. The cost change
    comes from the lower or higher volume, not from a different network.
  - **Parcel rates.** Rates 20% higher (S04) add a fifth hub (Porto Alegre) and raise the hub share to 58.7%. Sweep SW5
    shows the same pattern: the dearer the parcel carriers, the more hubs pay.
  - **Truck rates.** Truck costs 20% higher (S05) change little: the same hubs at R$ 1.58 M more.
  - **Hub failure.** With the São Paulo hub closed and the other three kept (S06), flows re-route, the hub share
    falls to 25.3% and cost rises R$ 3.20 M a year.
  - **Partial adoption.** If only half of each flow may use a hub (S07), only Rio de Janeiro and Belo Horizonte
    stay worth opening, and just R$ 1.34 M of the saving against S00 remains.
- **Q5, faster service.** Five points more shipments within 10 days (S08) cost R$ 20.68 M (11.8%) more than
  S01 and need eleven hubs. Daily departures (S09) cost R$ 4.34 M more for 0.9 points.

## Sensitivity sweeps

Each sweep changes one input over a grid and solves the model at every point, keeping every point's row and status. A
sweep may go past an input's documented range: it tests how robust the decision is, not how likely the value is.

| Sweep | What changes | Values tested | Volume | Question |
|---|---|---|---|---|
| SW1 | volume (× design-year volume) | 1, 2, 3, 5, 10, 20, 30, 50, 75, 100 | the grid | Break-even volume (Q2) |
| SW2 | hub fixed cost (rent, occupancy add-on, fixed staff) × multiplier | 0.25 to 3, step 0.25 | 100× | Rent uncertainty |
| SW3 | truck trip cost × multiplier | 0.5 to 2, step 0.25 | 100× | ANTT floor vs market rate |
| SW4 | `linehaul.load_factor` | 0.4 to 0.9, step 0.1 | 100× | Cube utilization unknown |
| SW5 | parcel freight, direct and last leg × multiplier | 0.6 to 1.4, step 0.1 | 100× | Freight paid is not carrier cost (Sec. 10) |
| SW6 | `network.departures_per_week` | 1, 2, 3, 5, 6 | 100× | Cost vs consolidation wait |
| SW7 | first-mile and hub handling cost per parcel × multiplier | 0.5 to 2, step 0.25 | 100× | Hub handling and first-mile cost per parcel unknown (combined, Sec. 20) |
| SW8 | `linehaul.circuity` | 1.1 to 1.5, step 0.1 | 100× | Road vs great-circle distance |
| SW9 | M2 service floor: share within D days | today's share up to the first infeasible share, step 0.01, for D = 5, 7, 10, 14, 21 | 100× | Cost-to-serve frontier (Q5): status-quo share up to the infeasible boundary |
| DM1 | volume and hub fixed cost together | SW1 volumes × fixed cost 0.5, 1, 2 | the grid | Decision map: hubs opened by volume and hub fixed cost |

SW2 is labelled "Hub rent" on the dashboard, but it scales the whole fixed cost of a hub: rent, the occupancy
add-on and fixed staff.

### Where the S01 hubs stay optimal

| Sweep | Input | S01 hubs optimal from | to | Points | Range stops at the grid's |
|---|---|---|---|---|---|
| SW1 | Volume (× design-year volume) | 75 | 100 | 2 of 10 | high end |
| SW2 | Hub fixed cost (× base) | 0.75 | 2 | 6 of 12 | — |
| SW3 | Truck trip cost (× base) | 0.75 | 1.75 | 5 of 7 | — |
| SW4 | Truck load factor | 0.4 | 0.9 | 6 of 6 | low and high end |
| SW5 | Parcel freight (× base) | 0.7 | 1.1 | 5 of 9 | — |
| SW6 | Departures per week | 2 | 5 | 3 of 5 | — |
| SW7 | First mile + hub handling (× base) | 0.5 | 2 | 7 of 7 | low and high end |
| SW8 | Road circuity | 1.1 | 1.5 | 5 of 5 | low and high end |

Each range is unbroken. Where a range stops at the end of the grid, the hubs may stay optimal beyond it; that was
not tested. The narrowest multiplier range is parcel freight (0.7 to 1.1). That matters because the freight model prices what
Olist's customers paid, not what carriers charge (see [freight_model.md](freight_model.md)).

### Break-even volume

| Hub fixed cost | Volume step | Hubs before | Hubs after |
|---|---|---|---|
| × 1 (SW1) | 30× → 50× | none | H_MG:S,H_RJ:S |
| × 1 (SW1) | 50× → 75× | H_MG:S,H_RJ:S | H_BA:S,H_MG:S,H_RJ:S,H_SP:S |
| × 0.5 (DM1) | 20× → 30× | none | H_RJ:S |
| × 0.5 (DM1) | 30× → 50× | H_RJ:S | H_MG:S,H_RJ:S,H_SP:S |
| × 0.5 (DM1) | 50× → 75× | H_MG:S,H_RJ:S,H_SP:S | H_BA:S,H_MG:S,H_RJ:S,H_SP:S |
| × 0.5 (DM1) | 75× → 100× | H_BA:S,H_MG:S,H_RJ:S,H_SP:S | H_BA:S,H_MG:S,H_PR:S,H_RJ:S,H_RS:S,H_SP:S |
| × 1 (DM1) | 30× → 50× | none | H_MG:S,H_RJ:S |
| × 1 (DM1) | 50× → 75× | H_MG:S,H_RJ:S | H_BA:S,H_MG:S,H_RJ:S,H_SP:S |
| × 2 (DM1) | 50× → 75× | none | H_RJ:S |
| × 2 (DM1) | 75× → 100× | H_RJ:S | H_BA:S,H_MG:S,H_RJ:S,H_SP:S |

At base costs the first hubs open between 30× and 50×. At half the fixed cost the first hub opens at 30×; at
double the fixed cost, at 75×. No tested combination opens a hub at 20× or below.

### Service frontier (SW9)

For each D, M2 is asked for one more point of shipments within D days, step by step, until no network can deliver
it.

| Within D days | Today (S00, model) | Highest share any network reaches | Same, no further speed-up |
|---|---|---|---|
| 5 | 24.5% | 26% | 24% |
| 7 | 44.8% | 51% | 48% |
| 10 | 69.0% | 77% | 75% |
| 14 | 85.6% | 91% | 91% |
| 21 | 95.4% | 97% | 97% |

Near each ceiling every extra point costs more. Within 10 days, 75%, 76% and 77% cost R$ 187.5 M → R$ 203.1 M → R$ 248.6 M a year. Read the last
point of each frontier as a wall, not a price. In the no-speed-up run, 91% within 14 days costs R$ 568.4 M a year
against R$ 236.7 M for 90%, with the same 18 hubs; almost all of the jump is truck cost
(R$ 67.8 M to R$ 406.4 M).

## No further speed-up (run 858)

The transit model carries the 2018 trend of faster deliveries one step into the design year
([transit_model.md](transit_model.md)). Run 858 removes that step and solves S00, S01, S08 and SW9 again.

| Case at 100× | Cost, R$ M | Hubs | Within 10 days | Mean days, purchase to delivery |
|---|---|---|---|---|
| S00_status_quo | 187.82 / 187.82 | 0 / 0 | 69.0% / 65.5% | 9.17 / 9.70 |
| S01_base | 175.28 / 175.28 | 4 / 4 | 70.7% / 68.1% | 9.02 / 9.43 |
| S08_service_target | 195.96 / 190.24 | 11 / 10 | 75.7% / 73.1% | 8.41 / 8.83 |

Each cell shows calibrated / no further speed-up. Costs and hubs for S00 and S01 do not change, because the cost
model does not depend on delivery days. Service is lower without the speed-up. S08 changes because its target is
set relative to S01's own service in the same run.

## Limitations

- One factor at a time. The only combined test is DM1 (volume × hub fixed cost).
- 100× is hypothetical. At design-year volume no hub pays.
- Hub capacity never binds: the highest use in any 100× scenario is 80.2% (S04). The capacity inputs
  (throughput per m², operating days) are therefore not tested.
- Parcel costs are the freight Olist's customers paid, used as a stand-in for carrier cost; SW5 tests ±40%.
- The full list is in [limitations.md](limitations.md); every input's source and test range is in
  [assumptions_ledger.md](assumptions_ledger.md).
