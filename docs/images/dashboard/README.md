# Dashboard screenshots

The seven pages of the Power BI report `powerbi/hubnet_dashboard.pbip` (Phase 12 and 12b), in page order. They are
pictures of the report for readers without Power BI; the report itself, its measures and their checks are in
`powerbi/` and `powerbi/measures.md`.

| File | Page | Size, px |
|---|---|---|
| `01_executive.png` | Executive | 1920 × 1080 |
| `02_demand_forecast.png` | Demand & forecast | 1920 × 1080 |
| `03_current_network.png` | Current network | 1920 × 1080 |
| `04_network_design.png` | Network design | 1920 × 1149 |
| `05_scenario_risk.png` | Scenario & risk | 1920 × 1080 |
| `06_sensitivity_explorer.png` | Sensitivity explorer | 1920 × 1080 |
| `07_recommendations.png` | Recommendations | 1920 × 1080 |

Network design is taller than the other pages (about 1150 px instead of 1080) to leave room for the page buttons below
its charts. The hidden page Checks (the measure reconciliation table) is not shown.

## How they were made

1. Power BI Desktop, report at commit `e1e04c9`, data refreshed from the frozen runs (`model.final_run`), slicers at
   their saved state: Network design on `S01_base`, Demand & forecast on region `ALL`, Sensitivity explorer on
   Hub rent (× base).
2. File > Export > Export to PDF. The PDF is not committed; its SHA-256 was `855b58181a7c74913919610b1a7cfa775553921b2ee89626a8b079ca6abea334`.
3. Each page rendered with pypdfium2 at 96/72 scale (one report pixel per image pixel) and cropped by the
   24-pixel margin the export adds on every side, by `scripts/render_dashboard_screenshots.py`.

## What the numbers are

Every page and visual carries its evidence class: [Observed] (the Olist base year as recorded), [Modeled] (a fitted
model scored on held-out data), [Forecast] (the design-year demand) or [Scenario] (a hypothetical case, such as
100× volume). The 100× results are what the network model recommends if volume were 100 times the design-year
volume (the base year grown by the forecast), not an observed outcome, and not advice about Olist's network today.

The figures are aggregates derived from the Brazilian E-Commerce Public Dataset by Olist (CC BY-NC-SA 4.0); no raw
records are shown. Like the rest of this repository's derived material, they are shared under the same licence,
for non-commercial use, with attribution.
