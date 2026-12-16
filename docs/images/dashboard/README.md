# Dashboard screenshots

The six report pages of `powerbi/hubnet_dashboard.pbip` as committed together with these images, exported on
2026-12-16 with Power BI Desktop 2.160.1233.0 (File > Export > Export to PDF), rendered at 96 dpi and cropped to the
1920 x 1080 report canvas.

| File | Page |
|---|---|
| `01_executive.png` | Executive: when do regional cross-dock hubs beat direct shipping? |
| `02_demand_forecast.png` | Demand & forecast: how much volume will the network carry? |
| `03_current_network.png` | Current network: how direct shipping performs today |
| `04_network_design.png` | Network design: the recommended hub network at 100x volume |
| `05_scenario_risk.png` | Scenario & risk: how robust is the hub network? |
| `06_recommendations.png` | Recommendations: what to do about regional hubs |

Every number on these pages was checked against the committed export in `outputs/tables`; the measures behind them
are listed, with their DAX and reconciled values, in `powerbi/measures.md`. Each visual title carries its evidence
class: [Observed], [Modeled], [Forecast] or [Scenario]. The 100x values are a hypothetical volume scenario, not an
observed result.

A screenshot is a picture of the report at export time: if the report or the frozen runs change, export the pages
again.
