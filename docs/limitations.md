# Limitations

What this project cannot tell you, and how much each gap matters. Each model page has its own list; this page
collects them in one place. The numbers here are recomputed from `outputs/tables` by
`tests/unit/test_docs_scenarios.py`.

## What the results are, and are not

- **A method, not advice for Olist today.** The data are one marketplace's orders from 2016–2018. The results show
  how to decide when regional hubs pay; they say nothing about Olist's network now.
- **At today's volume no hub pays.** Every hub network in the results is at 100× the design-year volume, a
  hypothetical scale chosen to study when hubs start to pay ([scenario_design.md](scenario_design.md)).
- **Costs are modeled, not booked.** No carrier invoice, warehouse lease or payroll is in the data.

## Data

- **Freight paid is not carrier cost.** The parcel price is what customers paid, which may include subsidies or
  margins. The four-hub answer holds for parcel freight between 0.7× and 1.1× its modeled level and
  changes outside that range.
- **The data end early in August 2018,** unevenly by region, so every time-based analysis stops at July 2018
  ([data_quality_report.md](data_quality_report.md)). Some late-July orders were still in transit at the cutoff; July
  is slightly short, most in the North and Northeast. This is stated, not corrected.
- **No carrier, service level or discount** is recorded per parcel, and order timestamps are per order, so
  multi-seller orders are left out of delivery-time models.
- **No transport mode, inventory, stock-out or purchase-order data,** so mode choice, inventory policy and supplier
  KPIs are out of scope ([kpi_dictionary.md](kpi_dictionary.md)).
- **Weight per shipment fell from 2017 to 2018;** design-year kg use the base-year average
  ([forecasting.md](forecasting.md)).
- **The North is thin.** No North-region sellers shipped in the final freight-fit months, so parcels sent from the
  North (including last legs from a North hub) get the reference region's effect and are flagged (CN-73). North
  demand is the least certain forecast.

## Models

- **Freight model:** its 3-month window was chosen on the holdout among three candidates, and small groups are
  reported but not gated ([freight_model.md](freight_model.md)).
- **Transit model:** the gates pass with thin margins, and it beats a lane-median baseline by only about 5%. Delivery
  times are therefore less certain than costs ([transit_model.md](transit_model.md)).
- **The 2018 speed-up.** The design year assumes deliveries keep getting faster for one more month. Without that
  step, costs and hubs do not change, but the highest share deliverable within 10 days falls from 77% to
  75%, and the cost of a faster promise becomes a range ([scenario_design.md](scenario_design.md)).
- **Forecast:** 19 months of history with one Black Friday, so no seasonal model; the demand band comes from
  3-month-ahead errors and understates 12-month uncertainty. The volume sweep covers far larger changes.

## Network model

- **One factor at a time.** Each scenario changes one input; the only combined test is volume × hub fixed cost (DM1).
- **Hub capacity never binds** (highest use 80.2%), so the capacity inputs are untested.
- **One national rent** for every hub city; regional rent data were too patchy. SW2 moves the whole hub fixed cost
  from 0.25× to 3×.
- **Each flow goes direct or through one hub,** with route pruning; the pruning was checked at looser settings.
- **Demand is deterministic** in each case: growth uses the central forecast (or the band's ends in S02 and S03),
  with no day-to-day variation, so peak loads and queueing are not modeled.
- **Delivery times are averages and probabilities** from the transit model, not a simulation of trucks and hubs.
- **The first mile of a hub route is priced but not counted in tonne-km;** it is not routed on a map.
- **Two price bases.** Rent and truck rates are in base-year reais; parcel freight stays at its June–July 2018
  level, 2.3% higher by the price index ([assumptions_ledger.md](assumptions_ledger.md#price-basis)).
- **Not modeled:** tolls and taxes on trucking (excluded from the ANTT table), the cost of setting up a hub,
  contract terms with carriers, and emissions (no sourced factors).

## Reproducibility

- **Same machine.** A full rebuild reproduced every stored table, but both runs were on one computer. Identical
  solver results on other processors or HiGHS versions are not claimed.
- **Figures** are byte-identical only with the same matplotlib and fonts; elsewhere only their titles and source
  hashes are compared.
- **The raw data are licensed** and not in the repository; anyone re-running the pipeline downloads them and checks
  them against `config/raw_files.yaml`.
- **CI runs the offline tests and the synthetic-data database tests;** the full rebuild needs the real files and
  runs locally.
- **Power BI Desktop runs on Windows only.** The report's model and pages are text files in git; the screenshots
  show it without the software.
