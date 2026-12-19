# Business problem

**Should a marketplace whose sellers ship every parcel directly to customers add a network of regional cross-dock
hubs, and if so, at what volume, where, and how robust is that choice?** This project answers that question for the
Olist marketplace's public 2016–2018 data. It is a decision method demonstrated on historical public data, not advice
about Olist's network today.

## The decision

Today every seller hands each parcel to a carrier, which takes it directly to the customer. The alternative is a
**cross-dock hub network**:

1. **First mile:** parcels are collected from sellers and brought together at a gateway in the sellers' state.
2. **Linehaul:** they travel together by truck to a hub near the customers.
3. **Handling:** the hub sorts them. A cross-dock holds no inventory; parcels leave within the day.
4. **Last leg:** a carrier delivers each parcel on a short final trip.

A hub replaces a long, expensive parcel trip with a cheap shared truck trip plus a short parcel trip. It adds hub
rent, staff, handling and truck trips, and each of those has a fixed part. So whether hubs pay off depends on
volume, distances and rates, and that is what the model weighs.

## Why it matters in this data [Observed]

From the base year, Aug 2017 – Jul 2018 (delivered shipments; one shipment = one seller's part of one order):

| Fact | Value | Source (outputs/tables) |
|---|---|---|
| Delivered shipments | 73,102 | mart_lane_state_base_year |
| Freight paid by customers | R$ 1.66 M (R$ 22.66 per shipment) | mart_lane_state_base_year |
| Share of shipped weight sent by sellers in São Paulo state | 70.4% | mart_origin_concentration |
| Freight paid per shipment, North vs Southeast customers | R$ 42.08 vs R$ 19.65 | mart_lane_state_base_year |
| Share of freight spend on the 10 most expensive of 379 lanes | 58.0% (8 of the 10 start in São Paulo) | mart_lane_state_base_year |

Supply is concentrated in one state and long lanes are expensive, which is the pattern that consolidation hubs are
designed for. The data also shows the obstacle: the base year moves about 171 tonnes in total, far too little to fill
trucks on most lanes.

## Questions answered

| ID | Question | Answered by |
|---|---|---|
| Q1 | At the observed volume, does any hub lower total logistics cost compared with direct shipping? | Scenario S01 at observed volume against S00 (all direct) |
| Q2 | At what volume does the first hub pay off, and where? | Volume sweep SW1 and the volume × rent decision map DM1 |
| Q3 | For a hub network: which cities, what size, which flows go through a hub, and what happens to cost and delivery time? | Scenario S01 at 100× volume |
| Q4 | How does the decision change under low or high demand, parcel and truck rate shocks, losing the busiest hub, or only half of sellers taking part? | Scenarios S02–S07, S09 |
| Q5 | What does a faster delivery promise cost? | Service frontier SW9 and scenario S08 |
| Q6 | Which lanes and regions drive cost and delivery time today? | SQL business queries and the Current network page |

The answers, with their numbers, are in the [README](../README.md) and on the dashboard.

## Why a volume multiplier

Truck trips and hubs have fixed costs, so at sample scale the honest answer may be "no hub pays off". That is a
valid result, and the model reports it first. Whether the dataset covers all of Olist's volume is not known, so the
design question becomes: **from what volume do hubs pay, and what network appears above it?** To answer it, the
model is also solved with every flow multiplied by a volume factor; the main stress tests run at 100×. Every such
result is labelled **[Scenario]** and is never presented as an observed Olist result.

## Scope

| In scope | Out of scope, and why |
|---|---|
| Data validation and a layered SQL model of the Olist tables | Inventory policy (safety stock, reorder points, EOQ): hubs are cross-docks and the data has no stock or replenishment records |
| SQL diagnostics of demand, lanes, service, dispatch and lateness | Customer segmentation, payments, review text: not part of the network decision |
| Fitted models of freight paid and delivery time; a narrow regional demand forecast | Vehicle routing: no stop-level data |
| Network optimisation: all-direct evaluation (M0), hub-location MILP with hub size and truck frequency (M1), delivery-time service frontier (M2) | Seasonal forecasting: only one Black Friday in the window |
| Scenarios, sensitivity sweeps and switch points | Emissions: no sourced factors |
| A Power BI decision dashboard on reporting views | Stochastic or multi-period optimisation: listed as extensions |

**Frame:** one strategic period; base year Aug 2017 – Jul 2018; design year Aug 2018 – Jul 2019, the base year grown
by the regional demand forecast; money in base-year Brazilian reais. Flows are deterministic; delivery time enters
through the probability, from the fitted transit model, that a parcel arrives within D days.

## How values are labelled

| Tag | Meaning |
|---|---|
| [Observed] | Present in the Olist data, or a direct calculation from it (sums, durations, distances) |
| [Modeled] | From a model fitted on the data and checked on held-out months |
| [Forecast] | The design-year demand projection |
| [Scenario] | A hypothetical case, such as 100× volume or a rate shock |

External reference values and analyst assumptions are listed with their sources and test ranges in
[assumptions_ledger.md](assumptions_ledger.md).
