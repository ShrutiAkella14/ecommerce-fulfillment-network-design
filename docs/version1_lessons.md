# Version 1 and what changed

An earlier attempt at this project used a different public dataset (a Kaggle e-commerce shipping table of 10,999
rows) and three PuLP models: a transportation LP and two facility-location MILPs. An audit (Nov 23, 2026) re-ran it
from the raw file and found the formulations correct but the results misleading: the data had no geography, no
freight cost and no distances, and several outputs did not match the code that was meant to produce them.

This project was built from scratch on different data. No code, results or files from version 1 were reused. The
version-1 figures below are quoted only to explain the errors and are not results of this project; a test
(`tests/unit/test_docs_decision_log.py`) checks that they appear nowhere else in the repository's documentation,
notebooks or code.

## Errors and what replaced them

| Version-1 error | What went wrong | What this project does | Where it is enforced |
|---|---|---|---|
| Customer-care calls used as "regions" | The column counting a customer's calls to customer care was renamed Region, so the model routed goods to "customers who called four times" | Real geography: every seller and customer is located from its postcode; regions are IBGE's five macro-regions | `core.dim_geo_zip` with geolocation checks G1–G7; `ref.state_region` |
| Product price used as freight cost | Lane cost was the average price of the items bought, so a "freight" shock multiplied product prices | Freight is the freight each customer paid, confirmed against the payment records; a validated model prices every parcel trip | Check S13 (payments = price + freight); [freight_model.md](freight_model.md) |
| A lane's transport mode taken from its first row | The file happened to start with air-freight rows, so 30 lanes were tagged by their first shipment. A +50% air-freight shock showed +22.9% cost; weighted by each lane's real mode mix it was +7.7% | No value is taken from a first row. Every lane figure is a sum, count, mean or percentile over all of its shipments | `sql/50_mart`; [data_dictionary.md](data_dictionary.md) |
| 21 of 30 lane distances were zero | Distances were typed by hand for 9 lanes; the rest defaulted to 0, and 40.9% of the planned flow rode zero-distance lanes | Every shipment has a great-circle distance from its two postcodes; a missing distance is refused | `NOT NULL` distance in `core.fact_shipment` (CN-45); 5 km model floor (CN-52); geolocation gate G2 |
| Objective in grams × product price, labelled dollars | The objective of about 8.27 billion mixed units and was charted as a cost | Every cost is in reais per year, split into five named parts that must add up to the total | Identity check 1 at every solve; a CHECK when scenario results are stored |
| Infeasible results charted as costs | A doubled-demand case was infeasible, but its value was saved, charted and fed into KPIs (utilization 214%) | An unsolved case keeps its row and status but can never carry a cost or a child row | CHECK constraints and database triggers (CN-82); `tests/integration/test_status_gate.py`; figures never plot an unsolved point |
| Stale output files | All six scenario output files held the same base plan, most likely because the command line ignored its scenario argument | Outputs are exported only from a frozen list of PASS runs, with a hash for every file; the exports are rebuilt and compared | `config/final_runs.yaml`; `run_manifest.json`; `hubnet export --check`; `tests/sql/test_outputs_export.py` |
| A scenario changed two things at once | The "close warehouse C" case also cut demand by 20%, so the saving was the demand cut | Each scenario changes exactly one factor against a named comparator | The scenario loader and a one-factor test (`tests/unit/test_scenarios_config.py`) |
| A service-level constraint that could never bind | Full demand was already forced, so the service sweep was flat by construction | The service floor (M2) binds: S08 costs more than S01, and every SW9 frontier ends at an infeasible target | Identity check 6 (service floor met); [scenario_design.md](scenario_design.md) |
| "Inventory" that was outbound flow | A variable called inventory was set equal to shipments | No inventory model: the data hold no stock levels or replenishment | [kpi_dictionary.md](kpi_dictionary.md), "Not reported, and why" |
| Emissions applied to grams on zero distances | A placeholder factor produced an emissions KPI | Emissions are not reported: no sourced factors for this freight mix | [kpi_dictionary.md](kpi_dictionary.md) |
| KPIs divided by the base case | Utilization and service in every scenario used the base case's demand and capacity | Each case's KPIs come from that case's own demand, costs and solution | `src/hubnet/kpis.py`; `tests/unit/test_kpis.py` |
| Duplicated model code and two command lines | A solver function was defined twice (the second silently replaced the first) and two different command-line files existed | One `optimize` package and one command line that lists only working commands | CN-09; `tests/unit/test_main_*.py` |
| Unpinned dependencies | A fresh install pulled a newer PuLP that broke the import | Exact versions pinned, plus a full lock file | `requirements.txt`, `requirements-lock.txt` (CN-03) |
| Machine-specific paths and notebooks run out of order | Notebooks depended on hidden state and a Windows path | Paths come from the project root and `.env`. Notebooks are committed without outputs; notebooks 02 and 03 read only the committed export and are re-run by a test | `tests/unit/test_notebooks.py` |
| No tests and no solver-status checks | Nothing verified a result | A test suite runs before every commit; every solve is checked against identities 1–7; a full rebuild reproduces every stored table | `tests/`; [architecture.md](architecture.md) |

## What carried over

Only the idea: a network-design model with open/close decisions, solved with PuLP. The formulations in version 1 were
correct textbook models; the lesson was that a correct model on data that does not describe a network produces
confident, wrong answers. This project starts from the data and the business question instead
([business_problem.md](business_problem.md)).
