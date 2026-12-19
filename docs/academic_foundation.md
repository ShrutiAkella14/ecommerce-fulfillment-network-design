# Academic foundation

The methods in this project come from my graduate course ESI 6323 Models for Supply Chain Management (University of
Florida, Spring 2025), taught from Chopra, *Supply Chain Management: Strategy, Planning, and Operation* (7th ed.,
2019). In the course I built these models in Excel Solver on textbook cases. This project is an independent
extension: the same ideas, built in SQL and Python on real public data, with validation, scenarios and a dashboard.
It was not assigned by the university, and no course files, slides, cases, data, prompts or solutions are included.

"Applied" below means I built and solved the method myself in a course assignment. "Course topic" means it was
taught but I had not implemented it before this project.

## What came from the course, and how it is used here

| Course concept | Chopra (7th ed.) | In the course | In this project |
|---|---|---|---|
| Distribution network options: direct shipping versus consolidation through cross-docks, cost against responsiveness | Ch. 4, Designing Distribution Networks and Applications to Online Sales | Applied: a written case analysis comparing distribution networks | The business question: when do regional cross-dock hubs beat direct parcel shipping? ([business_problem.md](business_problem.md)) |
| Capacitated facility location: binary open/size decisions linked to capacity, fixed plus variable cost | Ch. 5, Network Design in the Supply Chain | Applied: a capacitated plant-location MILP with two plant sizes, solved in Excel Solver | M1: which hub cities open, in which size, with each hub's fixed cost and capacity ([model_formulation.md](model_formulation.md)) |
| Demand allocation (transportation) model | Ch. 5 | Course topic | Each flow's share sent direct or through each hub, inside M1 |
| Transportation design: consolidation, truckload versus parcel, frequency against cost, tailored routes | Ch. 14, Transportation in a Supply Chain | Course topic | Truck linehaul to hubs with a minimum departure frequency; the parcel last leg; the cost-versus-speed trade-off (S09, SW6, SW9) |
| Supply chain drivers and metrics: facilities, transportation, cost against responsiveness | Ch. 3, Supply Chain Drivers and Metrics | Course topic | The KPI set: cost per shipment, hub share, share delivered within D days ([kpi_dictionary.md](kpi_dictionary.md)) |
| Time-series forecasting: moving average, simple exponential smoothing, Holt's trend method | Ch. 7, Demand Forecasting in a Supply Chain | Applied: moving average against exponential smoothing, and Holt's method, on a textbook demand series | The design-year demand forecast by region ([forecasting.md](forecasting.md)) |
| Forecast error: MAD, MSE, MAPE | Ch. 7 | Applied: error metrics computed to compare methods | MAE (the same measure as MAD), RMSE (√MSE), MAPE and bias, on held-out months |
| Scenario and sensitivity analysis on an optimization model | Ch. 8, Aggregate Planning (the course's scenario assignment) | Applied: six workforce × overtime scenarios on a production-planning LP | One-factor scenarios S00–S09 and sweeps SW1–SW9 ([scenario_design.md](scenario_design.md)) |

## What this project adds beyond the course

- **Data engineering:** a PostgreSQL pipeline from nine raw files to a validated model, with 95 data-quality checks
  and geolocation of every seller and customer ([data_quality_report.md](data_quality_report.md)).
- **Fitted cost and time models:** regression models for parcel freight and delivery time, checked month by month
  on held-out data against simple baselines with pass/fail rules set in advance
  ([freight_model.md](freight_model.md), [transit_model.md](transit_model.md)).
- **Forecast evaluation:** rolling-origin evaluation with identical test months for every method, and MASE (Hyndman
  & Koehler, 2006), which the course did not cover.
- **The network model in code:** PuLP with the HiGHS solver; truck lanes with a minimum frequency; a service-floor
  variant (M2); solver-status rules so that no unsolved case can show a cost.
- **Reproducibility:** a frozen run set, an exported results set with a hash for every file, a full rebuild that
  reproduces every stored table, and a test suite run before every commit ([architecture.md](architecture.md)).
- **Decision support:** a Power BI report built on read-only views of the frozen results.

## Course methods not used here, and why

| Method | In the course | Why it is not in this project |
|---|---|---|
| Winters' seasonal method | Attempted | 19 months of data hold one Black Friday: not enough to estimate seasonality |
| EOQ, EPQ, joint replenishment | Applied | The data hold no inventory, order costs or holding costs |
| Safety stock, reorder point, fill rate, newsvendor | Course topics | No stock levels, replenishment lead times or stockouts in the data |
| Aggregate planning and S&OP | Applied | The question is about distribution, not production |
| Decision trees | Applied | Demand uncertainty is handled by the forecast band and the volume sweep instead |

These would fit a project built on inventory data; they were left out rather than fed with invented inputs.
