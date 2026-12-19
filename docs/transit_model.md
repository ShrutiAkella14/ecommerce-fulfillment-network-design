# Transit-time model

**TM1 predicts how many days a carrier takes from pickup to delivery, from distance, whether the parcel stays in one
state, the origin and destination regions and the purchase month.** Combined with each seller's observed handoff time,
it gives the probability that a parcel arrives within D days of purchase, by the direct route or through a hub. On the
held-out months Apr – Jul 2018 its error is 3.66 days, against 3.86 for a lane-median baseline, and its predicted
on-time shares are within 5 points of the observed ones at every D. [Modeled]

## What it predicts

Purchase-to-delivery time splits into two parts, both from Olist timestamps:

- **Handoff:** purchase → handed to the carrier (seller processing, including payment approval).
- **Carrier transit:** handed to the carrier → delivered. This is what TM1 models.

Carrier and delivery dates exist only per order, so orders with more than one seller are excluded from the fit
(1,278 orders), as are orders with missing or out-of-order timestamps.

## Model

```latex
\ln \max(t, 0.25) = \beta_0 + \beta_1 \ln d + \beta_2\,\text{same\_state} + \text{origin region} + \text{destination region} + \text{month} + \varepsilon
```

- **t** carrier transit days (floored at 6 hours); **d** great-circle km, floored at 5 km as in the freight model.
- **ε** is not assumed normal: the model keeps the **empirical distribution** of residuals from the latest month
  (Jul 2018, 6,023 parcels).
- Probability of arriving within D days, for a parcel with handoff h and extra route time τ (0 for direct):

```latex
P(\text{total} \le D) = \hat F_\varepsilon\big(\ln(D - h - \tau) - \hat\mu\big)
```

- **Hub route:** τ = waiting for the next truck (half the time between departures) + driving time (road km ÷ speed ×
  driving hours per day) + hub dwell; μ̂ then uses the hub → customer distance.
- A commodity's probability is the average over its base-year shipments, so each shipment keeps its own handoff time.

## Delivery got faster through 2018, so the trend is carried forward

Transit times fell steadily in 2018: June and July 2018 were 21% and 27% faster than May for the same parcel (month
effects −0.235 and −0.320). A model fitted on the past would predict the design year too slow. TM1 therefore sets the
design-year location one step ahead, using Holt's level-and-trend idea on the month effects (CN-65):

```latex
\text{location}_{t} = e_{t-1} + \varphi\,(e_{t-1} - e_{t-2})
```

φ was chosen by a rule fixed before testing: the smallest of 0, 0.5 and 1 that passes all three gates. The rule picked
**φ = 1.0**. The design-year shift is −0.405 on the log scale (× 0.667 the May 2018 transit time), one step past July
and never extrapolated further.

## Validation

- **Rolling refit, one month ahead,** on the 3 months before each holdout month (CN-63); holdout months Apr – Jul 2018
  (as stored in `model_transit_fit.csv`).
- **Baseline T0:** median transit per seller state × customer state lane (falling back to region pair, then national),
  refitted the same way.
- **Gates** (fixed before results; CN-64): (a) TM1's MAE at most 1.05 × T0's; (b) overall predicted vs observed share
  delivered within D days, within 5 points at D = 5, 7, 10, 14 and 21; (c) the same within 10 points for each
  destination region holding at least 5% of parcels. All three pass.

Median-days error on the holdout ([model_transit_fit_eval.csv](../outputs/tables/model_transit_fit_eval.csv)):

| Group | Parcels | T0 MAE, days | TM1 MAE, days |
|---|---|---|---|
| all parcels | 25,241 | 3.86 | 3.66 |
| destination CO | 1,468 | 4.08 | 3.93 |
| destination N | 427 | 8.71 | 7.66 |
| destination NE | 2,324 | 7.09 | 6.68 |
| destination S | 3,392 | 4.26 | 4.06 |
| destination SE | 17,630 | 3.22 | 3.06 |

Share of parcels delivered within D days of purchase, predicted vs observed (difference in points)
([model_transit_calibration.csv](../outputs/tables/model_transit_calibration.csv)):

| Group | Share of parcels | Within 5 days | 7 days | 10 days | 14 days | 21 days | Gated |
|---|---|---|---|---|---|---|---|
| all parcels | 100.0% | 24.1 vs 20.0 (+4.2) | 39.7 vs 36.7 (+3.0) | 58.3 vs 60.3 (-2.0) | 74.2 vs 78.0 (-3.8) | 87.9 vs 92.0 (-4.1) | yes |
| destination CO | 5.8% | 7.3 vs 4.0 (+3.3) | 19.0 vs 12.1 (+6.9) | 39.9 vs 39.2 (+0.7) | 61.6 vs 67.4 (-5.8) | 81.6 vs 91.1 (-9.5) | yes |
| destination N | 1.7% | 0.7 vs 0.2 (+0.5) | 3.3 vs 1.9 (+1.4) | 11.6 vs 9.6 (+2.0) | 28.5 vs 24.8 (+3.7) | 55.7 vs 57.1 (-1.4) | no |
| destination NE | 9.2% | 3.2 vs 1.6 (+1.6) | 8.9 vs 3.8 (+5.1) | 23.2 vs 17.0 (+6.3) | 44.9 vs 39.2 (+5.6) | 69.7 vs 70.1 (-0.4) | yes |
| destination S | 13.4% | 12.6 vs 7.1 (+5.4) | 26.5 vs 21.1 (+5.4) | 47.4 vs 50.1 (-2.7) | 67.2 vs 76.1 (-9.0) | 84.5 vs 93.4 (-9.0) | yes |
| destination SE | 69.8% | 31.1 vs 26.7 (+4.4) | 48.9 vs 46.9 (+2.0) | 67.7 vs 71.0 (-3.3) | 81.6 vs 85.7 (-4.1) | 92.3 vs 95.5 (-3.3) | yes |

## Final fit

Refitted on May – Jul 2018 (18,578 parcels; R² on the log scale 0.53, in sample). Distance elasticity 0.284 (10%
farther → about 2.7% more days); same state × 0.70 days. All terms with standard errors are in
[model_transit_fit_coef.csv](../outputs/tables/model_transit_fit_coef.csv).

## Limitations

- **Thin margins:** gate (b) passes by 0.8 points at 5 days; in gate (c), the Centre-West (−9.5 at 21 days) and the
  South (−9.0 at 14 and 21 days) come within about 1 point of the 10-point limit.
- **TM1 beats the lane median by about 5%,** not by much; delivery-day results are therefore less certain than cost
  results.
- **The design year assumes one more month of the 2018 speed-up.** This is the most optimistic service input, so it is
  tested: the "no further speed-up" variant (run 858, CN-83) holds transit at the July 2018 level. The all-direct and
  base hub cases keep the same cost to the cent and the same hubs; only delivery-time results move: the 10-day ceiling
  drops from 77% to 75%, and the cost of a faster promise becomes a range.
- Timestamps are per order, the carrier is unknown, and the cause of the 2018 speed-up is not in the data.
