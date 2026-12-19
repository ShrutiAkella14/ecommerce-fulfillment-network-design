# Attribution

This file says who did what in this project and where everything outside my own work comes from.

## Authorship and AI assistance

I am the author of this project and I am responsible for every result in it. I used an AI assistant, Claude
(Anthropic), as a tool throughout the build. It is not an author.

| Area | My part | AI assistance |
|---|---|---|
| Ground rules | Wrote the project brief the work had to follow: research before code, every number traceable to an output table, real data and assumptions labelled apart, no course material published, none of the version-1 errors repeated | Worked within those rules |
| Foundation | The models extend what I learned and applied in my graduate coursework (see below) | — |
| Direction | Chose the Olist marketplace data over the shipping dataset of my first attempt, chose PostgreSQL as the database, and approved the frozen architecture | Researched the options and drafted the specification |
| Design decisions | Approved every change to the frozen design before it was built; each one is recorded with its date and reason in [docs/decision_log.md](docs/decision_log.md) | Proposed changes with their reasons |
| Build and runs | Ran every database build, model run and test suite on my own machine (Windows, PostgreSQL, Python); nothing was committed unless the full test suite passed | Drafted the code, SQL, tests and DAX measures |
| Power BI | Built the 7-page report by hand in Power BI Desktop; asked for the dashboard to go further than static pages and approved the interactive scenario and sensitivity explorers | Drafted the measures and page plans |
| Verification | Reviewed every dashboard page before committing it; every value on it was checked against the published output tables | Cross-checked numbers and wrote the tests that recompute them |
| Documentation | Reviewed each document for accuracy before committing it | Drafted the documents |

**What the checks caught.** AI drafts were treated as untrusted until they ran and matched the outputs. Examples
from the build:

- A draft dashboard subtitle gave the base year as Sep 2017 – Aug 2018; the date table showed Aug 2017 – Jul 2018.
- Without page filters, the hub table added up all scenario cases and showed a hub that opens in only one of them.
- A field taken from the wrong table cross-joined a scenario table into a total of R$ 1,474.29 M.
- A proposed drill-through emptied the Network design page; it was replaced by a slicer.

Each was found by comparing what the report showed with the output tables, and fixed before it was committed.

Commits carry a `Co-Authored-By: Claude` trailer, so the git history records the same assistance.

## Academic foundation

The modeling approach comes from ESI 6323 Models for Supply Chain Management at the University of Florida, where I
built a capacitated plant-location model in Excel Solver and compared forecasting methods (moving average,
exponential smoothing, Holt's method) in Excel, on textbook cases. [docs/academic_foundation.md](docs/academic_foundation.md)
maps each course concept to where it is used. The course text was:

- Chopra, S. (2019). *Supply Chain Management: Strategy, Planning, and Operation* (7th ed.). Pearson.

This repository is an independent extension of that coursework. It was not assigned by the university. No course
files, slides, textbook data, assignment prompts or solutions are included.

## Data

- **Brazilian E-Commerce Public Dataset by Olist**, Kaggle:
  https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce. Licensed CC BY-NC-SA 4.0. The raw files are not
  redistributed; see [data/README.md](data/README.md) for how to obtain and verify them, and
  [DATA_LICENSE.md](DATA_LICENSE.md) for the terms that apply to everything derived from them.

Olist did not take part in this project and does not endorse it.

## External reference values

Every external value used by the model is listed with its source in
[config/parameters.yaml](config/parameters.yaml) and the reference SQL in [sql/30_ref](sql/30_ref). The main ones:

| Value | Source |
|---|---|
| State to macro-region mapping | IBGE, Divisão Regional do Brasil (Grandes Regiões) |
| Price index for converting money to base-year reais | IBGE SIDRA table 1737 (IPCA number index) |
| Linehaul truck tariff | ANTT Resolução 5.820/2018, minimum road-freight table for general cargo |
| Warehouse asking rents | Colliers (Q3 2017), CBRE (Q3 2018) and JLL (Q4 2018) market figures, as reported in the trade press |
| Cubic-weight divisor | Correios / IATA convention, 6,000 cm³ per kg |
| Road circuity factor | Ballou, Rahardja & Sakai (2002), Brazil value |
| Truck speed | ESALQ-LOG/USP technical report for ANTT |
| Driving hours per day | Lei 13.103/2015, art. 235-C |
| Minimum wage 2018 | Decreto 9.255/2017 |

Method references (MASE, smearing estimator and others) are in [docs/references.md](docs/references.md).

## Software

PostgreSQL; Python with pandas, NumPy, SciPy, SQLAlchemy, psycopg, statsmodels, matplotlib, PyYAML and pytest; PuLP
(https://github.com/coin-or/pulp) with the HiGHS solver (https://highs.dev), and COIN-OR CBC
(https://github.com/coin-or/Cbc) as a cross-check; Microsoft Power BI Desktop. Exact versions are pinned in [requirements.txt](requirements.txt) and
[requirements-lock.txt](requirements-lock.txt). The dashboard screenshots are rendered with pypdfium2, a documentation
tool outside the pinned environment.

## Version 1

An earlier attempt at this project used a different public shipping dataset and contained errors that are
documented, with what changed, in [docs/version1_lessons.md](docs/version1_lessons.md). No code, results or files
from it were reused.
