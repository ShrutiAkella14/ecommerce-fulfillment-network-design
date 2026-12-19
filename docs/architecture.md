# Architecture

The project is one pipeline: the Olist CSVs are loaded into a layered PostgreSQL database, Python fits the cost,
transit and demand models and solves the network optimisation, the results go back into the database and out to
`outputs/`, and Power BI reads a reporting layer of views. Every result shown anywhere comes from a frozen, validated
model run.

## Data flow

```mermaid
flowchart LR
    csv["data/raw<br/>9 Olist CSVs<br/>(not in git)"] -->|hubnet load<br/>size + SHA-256 checked| raw
    refsrc["sql/30_ref<br/>external values<br/>with sources"] --> ref

    subgraph pg["PostgreSQL database olist_network"]
        raw["raw<br/>text copies"] --> stg["stg<br/>typed + flagged"]
        stg --> core["core<br/>dimensions, facts,<br/>distances"]
        ref["ref<br/>IBGE, IPCA,<br/>ANTT, rents"] --> core
        core --> mart["mart<br/>business aggregates,<br/>model inputs"]
        model["model<br/>runs, fits, forecasts,<br/>scenario results"]
        dq["dq<br/>check log"]
        bi["bi<br/>28 reporting views"]
        mart --> bi
        model --> bi
    end

    mart -->|read| py["Python package hubnet<br/>freight + transit models,<br/>forecast, MILP (PuLP + HiGHS)"]
    py -->|write, status-gated| model
    stg & core & mart -.->|checks| dq
    model -->|hubnet export<br/>frozen runs only| out["outputs/tables<br/>outputs/figures<br/>run_manifest.json"]
    bi -->|Import, read-only login| pbi["Power BI report<br/>powerbi/*.pbip"]
```

## Database layers

| Schema | Holds | Built by | Rule |
|---|---|---|---|
| `raw` | The 9 Olist CSVs as text, plus source file, row number and load time | `hubnet load` | Byte-faithful: every column is text, no row is changed or removed |
| `stg` | Typed, renamed source tables with data-quality flags | `sql/20_stg` | Rows are flagged, not deleted; the one exception is one review per order |
| `ref` | External values: state to macro-region, IPCA price index, ANTT truck tariff, warehouse rents | `sql/30_ref` | Every value carries its source |
| `core` | Dimensions and facts at stated grains: orders, items, shipments (order × seller), products, geography, distances, hub candidates | `sql/40_core` | Distances are computed in SQL only (`core.fn_haversine_km`) |
| `mart` | Aggregates that answer business questions, and the model's input flows | `sql/50_mart` | Every mart total reconciles with its core total |
| `model` | Everything Python writes: runs, fitted coefficients, forecasts, network inputs, scenario and sweep results, post-solve checks | `hubnet` commands | Every row carries its `run_id`; results of an unsolved case carry no cost |
| `dq` | The data-quality log: one row per check per run | `hubnet load`, `hubnet check` | A BLOCK-level failure stops the pipeline |
| `bi` | The only objects Power BI reads: 13 views over observed data and 15 over model results | `sql/60_bi`, `sql/70_model` | Model views show only the frozen runs in `model.final_run` |

`sql/95_access` grants a separate login, `hubnet_bi`, read access to the `bi` views and nothing else.
`sql/analysis` holds the business queries (BQ01–BQ14), each answering one stated question.

Build rules:

- SQL files are numbered and run in order by `hubnet build-sql`; each layer is dropped and rebuilt, so a rebuild
  gives the same result every time. No table is created by hand.
- A row excluded from a model keeps a flag (`include_in_*`) and is counted in the check log; it is not deleted.
- Database credentials come from `.env`, which is never committed; `.env.example` lists the settings without values.

## Python package `hubnet`

| Area | Modules | Role |
|---|---|---|
| Access and build | `config`, `params`, `db`, `ingest`, `sqlrun`, `dq`, `download` | Configuration, the single database connection, raw load, SQL build, check log, data download |
| Fitted models | `freight_model`, `freight_run`, `transit_model`, `transit_run`, `forecast`, `forecast_run` | Freight paid per parcel, purchase-to-delivery time, regional demand forecast; each run validated against gates before it is stored |
| Network model | `network_inputs`, `optimize/models`, `optimize/checks`, `optimize/results`, `optimize/validation` | Builds the model inputs; M0 (all direct), M1 (hub-location MILP), M2 (service frontier); post-solve identity checks; status vocabulary |
| Analysis | `scenarios`, `sensitivity`, `no_speedup`, `kpis`, `route_kpis` | One-factor scenarios, sweeps and switch points, the transit variant, KPIs |
| Results | `model_store`, `freeze`, `export`, `compare`, `figures`, `plots`, `bi` | Stores runs, freezes the final runs, exports `outputs/`, compares two databases, draws figures |

Only `db` talks to PostgreSQL. The model formulation is in [model_formulation.md](model_formulation.md).

## Pipeline

The command-line tool runs the stages in this order; `hubnet run-all --database <name>` runs them all and stops at the
first stage that fails.

```text
load -> build-sql -> check -> fit-freight -> fit-transit -> forecast -> inputs
     -> sensitivity -> scenarios -> no-speedup -> kpis
```

Then, for the published results:

1. `hubnet freeze` loads [config/final_runs.yaml](../config/final_runs.yaml) into `model.final_run`. These nine runs
   are the only ones the `bi` views, the export and the figures use. A database trigger refuses a listed run that is
   missing, not PASS, or of another command.
2. `hubnet export` writes the frozen runs and the aggregate marts to `outputs/tables/*.csv` and
   `outputs/run_manifest.json` (commit, configuration hashes, package versions). `hubnet export --check` compares a
   fresh export with the committed files.
3. `hubnet figures` draws the figures in `outputs/figures/` from the exported tables only, with no database.

## Status gating

A solve is reported as `Optimal` only when the solver proves optimality. Every solved case is checked after the solve:
the cost parts add up to the objective, every shipment is routed once, no hub carries more than its capacity, no
flow uses a closed hub or an inactive lane. A case that is infeasible or not solved keeps its row with its status and
no cost. A run is marked PASS only when all of its checks pass, and only PASS runs can be frozen.

## Power BI layer

The report `powerbi/hubnet_dashboard.pbip` imports the `bi` views from the local database through the read-only
`hubnet_bi` login. It is saved as a Power BI project: the model (TMDL) and the pages (JSON) are text files in git;
the imported-data cache is git-ignored. Its measures are documented and reconciled in
[powerbi/measures.md](../powerbi/measures.md).

## Tests

- `tests/unit`: no database needed; includes known-answer model tests, the forecast window tests, and checks of
  the Power BI project files and measure values against `outputs/tables`.
- `tests/sql` and `tests/integration`: run against the built database, or against an empty test database with
  synthetic data.
- Continuous integration ([.github/workflows/tests.yml](../.github/workflows/tests.yml)) runs the offline tests and
  the tests that need only an empty PostgreSQL database and synthetic data. The full rebuild needs the Olist files,
  which are never committed, so it is run locally: `hubnet run-all` into a second database, then `hubnet compare`.

## Repository layout

```text
config/            parameters, scenarios, sweeps, frozen runs, raw-file checksums
data/README.md     how to obtain and verify the Olist files (data/raw is git-ignored)
sql/               numbered build files per layer, data-quality checks, business queries
src/hubnet/        the Python package and command-line tool
tests/             unit, sql and integration tests
notebooks/         three walkthrough notebooks (outputs stripped)
outputs/           exported tables, figures and run manifest from the frozen runs
powerbi/           the Power BI project and measures.md
scripts/           data download and dashboard screenshot rendering
docs/              this documentation; docs/images/dashboard holds the report screenshots
```

Where this differs from the plan in the frozen architecture: external reference values live in `sql/30_ref` with
their sources instead of separate CSV files in `data/reference/`; the dashboard screenshots are in
`docs/images/dashboard/` instead of `powerbi/screenshots/`; the solver is HiGHS, with CBC kept as a cross-check
(change note CN-80, because CBC stalled on the service-frontier model). Every such change is listed in
[decision_log.md](decision_log.md).
