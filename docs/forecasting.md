# Demand forecast

**The forecast sets how many shipments the network must carry in the design year (Aug 2018 – Jul 2019), with a low and
high band, for the whole network and each of the five regions.** Four coursework methods were compared on identical
held-out months; flat methods won everywhere, so the design year is the 2018 level held flat: 76,323 shipments
nationally, 2.8% above the base year, with a band of ±9.6%. [Forecast]

## Series and window

- Monthly shipments by customer macro-region and nationally (6 series), from `mart_demand_monthly_region`, counting
  orders that were not canceled or unavailable.
- Window **Jan 2017 – Jul 2018** (19 months). 2016 has almost no orders and August 2018 is incomplete (CN-67).

## Methods

Naive (next month = this month), 3-month moving average, simple exponential smoothing (SES) and Holt's linear trend,
each written from its recursion and cross-checked against statsmodels in the tests. Smoothing parameters are chosen by
grid search (0.05 to 0.95) on one-step squared error within the training months only. Seasonal (Winters) methods are
left out: 19 months contain one Black Friday, not enough to estimate seasonality.

## Evaluation

- **Rolling origin.** The first fit uses Jan – Dec 2017. From each origin month the methods forecast 1, 2 and 3 months
  ahead, and only targets up to Jul 2018 are scored: h = 1 from origins Dec 2017 – Jun 2018 (7 forecasts per method),
  h = 2 from Dec 2017 – May 2018 (6), h = 3 from Dec 2017 – Apr 2018 (5).
- **Same pairs for every method** at each horizon, so no method is favoured by easier months. Training always ends
  before the target month; the database refuses any row that breaks this.
- **Metrics:** MAE, RMSE, MAPE, bias (forecast − actual) and MASE: the MAE divided by the in-sample error of the naive
  method on that training window (Hyndman & Koehler, 2006). MASE below 1 means better than naive.
- **Selection rule** (fixed in advance): the lowest mean MASE over h = 1–3 if it is below 1, otherwise naive.

Mean MASE by series and method; the selected method in bold
([model_forecast_metric.csv](../outputs/tables/model_forecast_metric.csv)):

| Series | Naive | MA(3) | SES | Holt | Selected |
|---|---|---|---|---|---|
| ALL | 0.68 | 0.65 | **0.59** | 1.81 | SES |
| N | 1.13 | **0.85** | 0.95 | 1.23 | MA(3) |
| NE | 0.78 | **0.64** | 0.69 | 1.02 | MA(3) |
| CO | 0.76 | **0.70** | 0.71 | 1.98 | MA(3) |
| SE | 0.72 | 0.73 | **0.67** | 1.85 | SES |
| S | 0.87 | 0.82 | **0.77** | 1.77 | SES |

**Holt is worst everywhere** and over-forecasts: it learns its trend from the 2017 ramp-up, while 2018 levelled off.
Every series selects a flat method, so the design year is the recent level held flat, not a growth curve.

## Design year and band

The selected method is refitted on all 19 months and forecasts Aug 2018 – Jul 2019. The band is
**central × (1 ∓ m)**, where m is the selected method's own 3-month-ahead MAPE for that series (CN-70). The spec's
original rule (minimum and maximum over the four methods) would have let Holt, the method shown to be worst, set the
high case. Growth g = design-year shipments ÷ base-year shipments
([model_forecast_summary.csv](../outputs/tables/model_forecast_summary.csv)):

| Series | Method | Band | Design-year shipments: low / central / high | Base year | Growth g: low / central / high |
|---|---|---|---|---|---|
| ALL | SES (α 0.75) | ±9.6% | 69,024 / 76,323 / 83,621 | 74,250 | 0.930 / 1.028 / 1.126 |
| N | MA(3) | ±16.0% | 1,089 / 1,296 / 1,503 | 1,331 | 0.818 / 0.974 / 1.129 |
| NE | MA(3) | ±8.6% | 6,619 / 7,244 / 7,869 | 7,056 | 0.938 / 1.027 / 1.115 |
| CO | MA(3) | ±10.0% | 4,145 / 4,604 / 5,063 | 4,434 | 0.935 / 1.038 / 1.142 |
| SE | SES (α 0.75) | ±10.7% | 46,683 / 52,294 / 57,906 | 50,982 | 0.916 / 1.026 / 1.136 |
| S | SES (α 0.65) | ±15.5% | 8,623 / 10,201 / 11,778 | 10,447 | 0.825 / 0.976 / 1.127 |

The regions are forecast independently; their sum is 0.9% below the national central forecast. This is reported,
not adjusted.

## How the network model uses it

- Each commodity's base-year volume is multiplied by its destination region's **g**: central for the base case S01,
  low and high for scenarios S02 and S03.
- Design-year weight = design-year shipments × the region's base-year kg per shipment.
- The volume question (when do hubs pay?) is not answered by this forecast: g is about 1.03, so the volume sweep up
  to 100× carries that question.

## Limitations

- One Black Friday (Nov 2017) sits inside the training months; the 2017 ramp-up inflates any trend method.
- A band from 3-month-ahead errors understates 12-month uncertainty; the volume sweep covers far larger changes.
- Weight per shipment fell from 2017 to 2018 (about 9% nationally); design kg uses the base-year average.
- North has small monthly counts (about 110 shipments a month), so its forecast is the least certain.
