# When do regional cross-dock hubs beat direct shipping?

[![tests](https://github.com/ShrutiAkella14/ecommerce-fulfillment-network-design/actions/workflows/tests.yml/badge.svg)](https://github.com/ShrutiAkella14/ecommerce-fulfillment-network-design/actions/workflows/tests.yml)

An end-to-end supply-chain decision-support project on Olist's public Brazilian e-commerce data (2016–2018):
PostgreSQL for the data and checks, Python for the cost, delivery-time and demand models, a mixed-integer network
model in PuLP with the HiGHS solver, and a Power BI report for the decision.

It is a reusable method for deciding when regional hubs pay, tested on one marketplace's 2016–2018 orders. It is not
advice about Olist's network today, and Olist had no part in it.

## Results

| Finding | Number | Tag |
|---|---|---|
| At design-year volume no hub pays: allowed to open hubs, the cheapest network still ships everything direct | R$ 1.88 M a year either way | Modeled |
| The first hub pays somewhere between 30× and 50× today's volume | first hubs: Belo Horizonte, Rio de Janeiro | Scenario |
| At 100× volume, four small hubs (São Paulo, Rio de Janeiro, Belo Horizonte, Salvador) cut cost | R$ 12.54 M a year (6.7%); 49.5% of shipments go through a hub | Scenario |
| The four-hub answer holds across the demand forecast band, truck costs +20%, and hub fixed cost from 0.75× to 2× | same four hubs | Scenario |
| It is most exposed to parcel rates and to sellers' take-up | holds for parcel rates 0.7×–1.1×; if only half of each flow may use a hub, just R$ 1.34 M of the saving is left | Scenario |
| Faster delivery is expensive and soon hits a ceiling | +5 points delivered within 10 days costs R$ 15.0–20.7 M a year more at 100×; about 77% within 10 days is the practical maximum (75% if deliveries stop getting faster) | Scenario |
| The models behind the costs were checked on held-out months | freight error R$ 6.94 per parcel against R$ 19.69 for a lane-average baseline; design-year demand 2.8% above the base year | Modeled, Forecast |

Every number above is recomputed from the committed results in `outputs/tables` by `tests/unit/test_readme.py`.
"Modeled" values come from validated models on the real data; "Scenario" values are hypothetical cases, such as 100×
volume; nothing here is a booked cost.

## The dashboard

Seven pages in Power BI, built on read-only views of the frozen results.

![Executive page](docs/images/dashboard/01_executive.png)

![Network design page](docs/images/dashboard/04_network_design.png)

The other pages: [Demand & forecast](docs/images/dashboard/02_demand_forecast.png),
[Current network](docs/images/dashboard/03_current_network.png),
[Scenario & risk](docs/images/dashboard/05_scenario_risk.png),
[Sensitivity explorer](docs/images/dashboard/06_sensitivity_explorer.png) and
[Recommendations](docs/images/dashboard/07_recommendations.png). Every value on them was checked against
`outputs/tables`; the measures and their checks are in [powerbi/measures.md](powerbi/measures.md).

## What is real and what is assumed

| Kind | Examples | Where |
|---|---|---|
| Observed | Orders, items, freight paid, delivery dates, seller and customer postcodes | Olist data, through 95 data-quality checks ([report](docs/data_quality_report.md)) |
| Modeled | Freight for any parcel trip, delivery-time probabilities, the all-direct cost | [freight](docs/freight_model.md) and [transit](docs/transit_model.md) models |
| Forecast | Design-year demand by region, with a band | [forecasting.md](docs/forecasting.md) |
| External values | ANTT truck tariff, warehouse rents, IPCA, minimum wage, road circuity | [assumptions_ledger.md](docs/assumptions_ledger.md), with sources |
| Assumptions | Hub size and staffing, handling productivity, truck load factor, departures a week | [assumptions_ledger.md](docs/assumptions_ledger.md), each with a range and the sweep that tests it |
| Scenarios | 100× volume, rate shocks, a hub failure, half adoption, a service target | [scenario_design.md](docs/scenario_design.md) |

## How it works

1. **Data (SQL).** Nine raw CSVs are loaded and checked, then built into clean layers: every seller and customer
   located from its postcode, every shipment given a distance, and aggregate marts for analysis
   ([architecture.md](docs/architecture.md), [data_dictionary.md](docs/data_dictionary.md)).
2. **Models (Python).** A freight model prices any parcel trip, a transit model gives the chance of delivery within
   5–21 days, and a forecast sets design-year demand. Each was validated on held-out months against a simple
   baseline, with pass rules set in advance.
3. **Network optimization (PuLP + HiGHS).** For every flow (seller state × customer postcode zone): ship direct, or
   truck to a hub and send the last leg from there? The model chooses hubs, sizes and truck lanes together, at lowest
   cost (M1) or with a delivery-time floor (M2) ([model_formulation.md](docs/model_formulation.md)).
4. **Scenarios and sweeps.** Ten one-factor scenarios at 1× and 100× volume, nine sensitivity sweeps and a
   volume × fixed-cost map ([scenario_design.md](docs/scenario_design.md)).
5. **Results and dashboard.** The final runs are frozen in `config/final_runs.yaml`, exported to `outputs/` with a
   hash for every file, and shown in Power BI through a read-only login.

The course concepts behind it (facility location, distribution networks, transportation, forecasting) are mapped in
[academic_foundation.md](docs/academic_foundation.md).

## Repository layout

```text
config/       parameters, scenarios, sweeps, frozen run list
sql/          the database, layer by layer (raw → stg → ref → core → mart → bi → model → dq → access)
src/hubnet/   the Python package and the `hubnet` command line
notebooks/    01 data diagnostics, 02 models, 03 network results (02 and 03 read only outputs/)
outputs/      exported result tables, run manifest, figures
powerbi/      the Power BI project (.pbip) and the measure checks
docs/         documentation (see below)
tests/        unit, database and integration tests
```

## Run it

Built and tested on Windows with PostgreSQL 17 and Python 3.12. Without a database, the offline tests run on their own:
`pytest -m "not db"`.

1. **Python environment**, from the repository folder:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m pip install -e .
   ```
2. **Database.** As the PostgreSQL admin (`psql -U postgres`), create the project's login and database. `\password`
   asks for each password, so none is typed into a command:
   ```sql
   CREATE ROLE hubnet LOGIN;
   \password hubnet
   CREATE DATABASE olist_network OWNER hubnet ENCODING 'UTF8' LOCALE 'C' TEMPLATE template0;
   REVOKE ALL ON DATABASE olist_network FROM PUBLIC;
   ```
   Then copy `.env.example` to `.env` and put the `hubnet` password in it. `.env` is git-ignored.
3. **Data.** Get the nine Olist CSVs into `data/raw/` and verify them ([data/README.md](data/README.md)):
   `.\.venv\Scripts\python.exe scripts\download_data.py` (needs a Kaggle API token) or download by hand and run it
   with `--check`.
4. **Pipeline.** Run every stage, from loading to the final KPIs:
   ```powershell
   .\.venv\Scripts\hubnet.exe run-all --database olist_network
   ```
   It stops at the first failing stage. The stages can also be run one by one; `hubnet --help` lists them.
5. **Tests.** `.\.venv\Scripts\python.exe -m pytest -q`. The database tests that change data use a separate
   database, `olist_network_test`, which must be created the same way as step 2.

A fresh run gives new run numbers. To point the dashboard at your own runs, put their numbers in
`config/final_runs.yaml` and run `hubnet freeze`.

## Open the Power BI report

1. **Read-only login.** As the PostgreSQL admin, create the login the report uses, then rebuild so it receives its
   rights (read access to the `bi` views only):
   ```sql
   CREATE ROLE hubnet_bi LOGIN;
   \password hubnet_bi
   ```
   ```powershell
   .\.venv\Scripts\hubnet.exe build-sql
   .\.venv\Scripts\hubnet.exe freeze
   ```
   `freeze` loads the runs listed in `config/final_runs.yaml`, the only runs the report shows (on a fresh rebuild, list
   your own run numbers first).
2. **Open** `powerbi/hubnet_dashboard.pbip` in Power BI Desktop (Windows). When asked, sign in to PostgreSQL
   `localhost:5432`, database `olist_network`, with **Database** credentials `hubnet_bi`, then **Refresh**.
3. The hub map on the Network design page uses the Azure Maps visual. If it stays blank, allow map visuals in
   Power BI Desktop's security options; the rest of the report does not need it.

The screenshots above were rendered from a PDF export of the report by `scripts/render_dashboard_screenshots.py`
([docs/images/dashboard/README.md](docs/images/dashboard/README.md)).

## Testing and reproducibility

- Every solve is checked against seven identities (cost parts add up, flows add up, trucks carry the load, …); an
  unsolved case can never show a cost, enforced in the database.
- Every data-quality check was shown to detect a planted or simulated defect, and a full rebuild from the raw files into a
  second database reproduced every stored table.
- The documentation is tested too: tables and numbers in `docs/` and this README are recomputed from
  `outputs/tables`, and every link must resolve.
- Limits: the rebuild ran on one machine; figures are byte-identical only with the same matplotlib and fonts.

## Documentation

| Topic | Documents |
|---|---|
| The question | [business_problem.md](docs/business_problem.md) |
| Data | [data_dictionary.md](docs/data_dictionary.md), [data_quality_report.md](docs/data_quality_report.md), [data/README.md](data/README.md) |
| Models | [freight_model.md](docs/freight_model.md), [transit_model.md](docs/transit_model.md), [forecasting.md](docs/forecasting.md), [model_formulation.md](docs/model_formulation.md) |
| Scenarios and KPIs | [scenario_design.md](docs/scenario_design.md), [kpi_dictionary.md](docs/kpi_dictionary.md), [assumptions_ledger.md](docs/assumptions_ledger.md) |
| Design and decisions | [architecture.md](docs/architecture.md), [decision_log.md](docs/decision_log.md), [version1_lessons.md](docs/version1_lessons.md) |
| Context | [academic_foundation.md](docs/academic_foundation.md), [limitations.md](docs/limitations.md), [references.md](docs/references.md) |

## Limitations

The parcel cost is the freight customers paid, not what carriers charge; every hub network in the results is at a
hypothetical 100× volume; delivery times rest on a fitted model that assumes the 2018 speed-up continued for one
more month (tested both ways). The full list is in [limitations.md](docs/limitations.md).

## Acknowledgements

- Built as an independent extension of my graduate coursework (ESI 6323, University of Florida); no course material
  is included.
- I used an AI assistant (Claude, by Anthropic) as a tool throughout; I am the author and responsible for every
  result. What it did and how its work was checked: [ATTRIBUTION.md](ATTRIBUTION.md).
- Data: Brazilian E-Commerce Public Dataset by Olist, Kaggle (CC BY-NC-SA 4.0).

## Licence

Code: MIT ([LICENSE](LICENSE)). Everything derived from the Olist data, including `outputs/` and the screenshots:
CC BY-NC-SA 4.0 ([DATA_LICENSE.md](DATA_LICENSE.md)).

## Author

Sai Shruti Akella · [GitHub](https://github.com/ShrutiAkella14) ·
[LinkedIn](https://www.linkedin.com/in/shruti-akella/)
