# Freight model

**FM1 predicts the freight a customer paid for a shipment from its weight, number of items, distance, whether it stays
in one state, the origin and destination regions and the purchase month.** It prices every parcel trip in the network
model: the direct trip from seller to customer and the last leg from a hub. On the held-out months Apr – Jul 2018 its
error is R$ 6.94 per parcel, against R$ 19.69 for a lane-average baseline. [Modeled]

## What it predicts

The target is `freight_paid`: the sum of `freight_value` over a shipment's items, one shipment being one seller's part
of one order. Payments reconcile with price + freight for almost every order, which confirms that this is the freight
the **customer paid** on the marketplace, not the carrier's cost (see [data_quality_report.md](data_quality_report.md)).
The direct cost and the hub last-leg cost are both priced on this same scale; sweep SW5 tests what happens if that
scale is wrong for both.

## Model

```latex
\ln F = \beta_0 + \beta_1 \ln w + \beta_2 \ln n + \gamma(\ln d) + \beta_3\,\text{same\_state} + \text{origin region} + \text{destination region} + \text{month}
```

- **F** freight paid (R$); **w** actual weight (kg); **n** items in the shipment; **d** great-circle km between the
  seller's and the customer's postcode centroids, floored at 5 km.
- **γ(ln d)** is piecewise linear in ln d with hinges at 100, 300 and 1000 km: the distance elasticity can differ by
  range while prices stay continuous.
- Region effects use the five IBGE macro-regions; the month effect is one term per purchase month.
- Fitted by ordinary least squares on the log scale (statsmodels).

Choices made on the data, each recorded as a change note:

| Choice | Why |
|---|---|
| Actual kg, not billable kg | The frozen spec kept billable kg only if it beat actual kg on validation; it did not (holdout MAE 7.35 vs 7.06). |
| ln(items) instead of items | A linear item term predicted up to 98× the freight paid for 15–21-item parcels; the log keeps large orders sensible (CN-54). |
| Distance floor 5 km | ln(0) is undefined, and freight per kg is flat below 20 km, so very short distances carry no price information (CN-52). |
| Parcels paying under R$ 1 excluded | Treated as promotions, not shipping prices (CN-53). |
| Hinges at 100, 300, 1000 km | Lets the distance curve bend (CN-58). |

## Prices rose in 2018, so price level is separated from shape

For the same weight and distance, freight was stable through 2017 and then stepped up in 2018. The final fit shows
the latest step directly: June and July 2018 cost about 10–11% more than May 2018 for the same parcel (table below).
A single fit over all months would therefore price the design year at an average of old and new prices.

The model separates the **shape** (how freight depends on weight and distance, priced at the base month, May 2018)
from the **level**: a factor equal to actual freight ÷ shape-predicted freight over May – Jul 2018. That factor,
**1.160**, sets the design-year price level (CN-55, CN-56). It replaces the spec's smearing correction, which served
the same purpose of making predicted totals match actual totals.

**Context for the two steps** (timing only; the data cannot show the cause, so neither is asserted):

- **March 2018:** the Correios raised contract prices for Sedex and PAC from 6 March 2018: about 8% on average
  between capitals and within states by the Correios' account, up to 51% on some interstate routes by Mercado Livre's
  ([Tecnoblog, Feb 2018](https://tecnoblog.net/noticias/correios-aumento-frete-2018/)).
- **June 2018:** a national truckers' strike ran from 21 to 31 May 2018; Medida Provisória 832 (27 May) and ANTT
  Resolução 5.820 (30 May) introduced minimum road-freight prices
  ([Senado, MP 832 summary](https://www12.senado.leg.br/publicacoes/estudos-legislativos/tipos-de-estudos/sumarios-de-proposicoes/mpv832);
  [Diário do Transporte, 25 Aug 2018](https://diariodotransporte.com.br/2018/08/25/levantamento-da-cni-aponta-transporte-rodoviario-12-mais-caro-apos-tabela-do-frete/)).
  The same ANTT resolution is the source of the linehaul tariff used by the network model.

## Validation

- **Rolling refit, one month ahead.** For each holdout month t, FM1 is refitted on the 3 months before t and priced
  with the level observed in month t − 1, so nothing from month t is used (CN-59). The 3-month window was the only one
  of three pre-declared candidates (3 months, 6 months, all months) that passed every gate.
- **Holdout months:** Apr – Jul 2018 (as stored in `model_freight_fit.csv`).
- **Baseline B0:** freight per kg by seller state × customer state lane, refitted and re-levelled in the same way.
- **Gates** (fixed before results; CN-57): (a) FM1's MAE below B0's; (b) FM1's total freight within ±5% of actual;
  (c) no region or distance band holding at least 5% of the spend beyond ±10%. All three pass.

Holdout results ([outputs/tables/model_freight_fit_eval.csv](../outputs/tables/model_freight_fit_eval.csv)):

| Model | Group | Parcels | Share of spend | MAE, R$ per parcel | Total error | Gated |
|---|---|---|---|---|---|---|
| B0 | all parcels | 25,920 | 100.0% | 19.69 | +1.1% | no |
| FM1 | all parcels | 25,920 | 100.0% | 6.94 | -2.5% | yes |
| FM1 | destination CO | 1,506 | 7.1% | 9.08 | -5.9% | yes |
| FM1 | destination N | 433 | 3.2% | 18.47 | -3.8% | no |
| FM1 | destination NE | 2,341 | 14.8% | 14.39 | -8.1% | yes |
| FM1 | destination S | 3,509 | 15.3% | 7.25 | -4.2% | yes |
| FM1 | destination SE | 18,131 | 59.6% | 5.47 | -0.3% | yes |
| FM1 | origin CO | 347 | 1.6% | 9.46 | -0.9% | no |
| FM1 | origin NE | 574 | 3.2% | 12.60 | -4.4% | no |
| FM1 | origin S | 3,363 | 16.4% | 9.34 | -7.5% | yes |
| FM1 | origin SE | 21,636 | 78.8% | 6.38 | -1.4% | yes |
| FM1 | distance 0-100 km | 5,430 | 11.4% | 3.65 | +3.4% | yes |
| FM1 | distance 100-300 km | 3,772 | 11.7% | 5.23 | -3.0% | yes |
| FM1 | distance 300-600 km | 8,137 | 31.6% | 6.32 | -0.1% | yes |
| FM1 | distance 600-1000 km | 4,568 | 20.2% | 7.30 | -3.4% | yes |
| FM1 | distance 1000-2000 km | 2,531 | 14.8% | 11.79 | -9.7% | yes |
| FM1 | distance 2000+ km | 1,482 | 10.4% | 17.39 | -4.4% | yes |

Total error is predicted ÷ actual total freight − 1. "Gated" groups hold at least 5% of the spend scored; the others
are reported only.

## Final fit

Refitted on May – Jul 2018 (19,131 parcels; R² on the log scale 0.716, in sample). Main terms
([model_freight_fit_coef.csv](../outputs/tables/model_freight_fit_coef.csv) has all 17 with standard errors):

| Term | Estimate | Reading |
|---|---|---|
| ln(actual kg) | 0.217 | 10% heavier → about 2% more freight |
| ln(items) | 0.729 | 2 items cost 1.66× one item |
| Distance elasticity, 0–100 km | 0.041 | nearly flat locally |
| Distance elasticity, 100–300 km | 0.243 | rises when leaving the local area |
| Distance elasticity, 300–1000 km | 0.078 | flatter within a region |
| Distance elasticity, over 1000 km | 0.499 | long haul is expensive |
| Same state | -0.272 | × 0.76 (about 24% cheaper) |
| June 2018 vs May 2018 | 0.099 | × 1.104 for the same parcel |
| July 2018 vs May 2018 | 0.106 | × 1.112 for the same parcel |

Distance elasticities are the slope of ln F in ln d within each range: the hinge coefficients added up. The stepped
curve is consistent with zone-based parcel pricing; that is a reading of the fit, not a sourced tariff fact.

**Range guard.** The fit covers 5–3,399 km between states and 5–927 km within a state. A hub last leg outside that
range would be flagged and not priced; every route option offered to the network model is inside it.

## How the network model uses it

- **Direct cost** of a commodity = the sum of predicted freight over its base-year shipments, seller to customer, at
  the design-year level, grown by the regional forecast.
- **Last-leg cost** via hub h = the same with the hub as origin (distance hub → customer, `same_state` for the hub's
  state).
- Both are on the customer-paid scale; truck, first-mile, handling and hub costs come from external tariffs and
  assumptions ([assumptions_ledger.md](assumptions_ledger.md)).

## Limitations

- Freight paid may include platform subsidies or margins, so it is not the carrier's cost. Sweep SW5 multiplies both
  parcel legs from 0.6× to 1.4×; the recommended four hubs stay optimal from 0.7× to 1.1×.
- The 3-month window was chosen on a holdout among three candidates; this is stated, not hidden.
- Small groups are reported but not gated: destination North has 433 holdout parcels and an MAE of R$ 18.47.
- Customer-paid freight is modelled per shipment; the carrier, service level and any discount are not in the data.
