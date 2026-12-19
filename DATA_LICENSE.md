# Data licence

This repository holds two kinds of material under two different licences.

| Material | Licence |
|---|---|
| Code: `src/`, `sql/`, `scripts/`, `tests/`, `config/`, `notebooks/`, the Power BI project definition in `powerbi/` | MIT, see [LICENSE](LICENSE) |
| Material derived from the Olist data: `outputs/tables/`, `outputs/figures/`, `docs/images/dashboard/`, and the numbers quoted in the documentation | CC BY-NC-SA 4.0, as below |

## The source data

The analysis uses the **Brazilian E-Commerce Public Dataset by Olist**
(https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), published under the Creative Commons
Attribution-NonCommercial-ShareAlike 4.0 International licence (CC BY-NC-SA 4.0,
https://creativecommons.org/licenses/by-nc-sa/4.0/).

The raw files are **not** included in this repository. [data/README.md](data/README.md) explains how to download them
and verify each file's size and SHA-256 before loading.

## Material derived from it

The output tables, figures and dashboard screenshots are aggregates computed from the Olist data: counts, sums,
model results and charts at seller, state, region, 3-digit postcode, lane, month or scenario level. They contain no
order, customer or product identifiers and no order-level records. One table, `mart_origin_concentration.csv`, has a
row per seller keyed by the anonymised seller ID published in the dataset. All of it is derived from the dataset, so
it is shared on the same terms:

- **Attribution:** credit "Brazilian E-Commerce Public Dataset by Olist (CC BY-NC-SA 4.0)" and link this repository.
- **Non-commercial:** no commercial use.
- **Share-alike:** anything you build from them must be shared under CC BY-NC-SA 4.0.

The same applies when these results are republished elsewhere, for example in a Kaggle notebook or a write-up:
credit the dataset, keep the use non-commercial and share under the same licence.

The Power BI project in `powerbi/` holds the report definition only. Its imported-data cache is git-ignored, so the
report shows data only after the database is built locally from the Olist files.

## What the results are, and are not

- The scenario results, including everything at 100× volume, are hypothetical model outputs for 2016–2018 public
  marketplace data. They are not observed outcomes and not advice about Olist's network today.
- Freight values are what customers paid on the marketplace, not carriers' costs.
- Olist did not take part in this project and does not endorse it.

The test fixtures in `tests/` are synthetic and contain no Olist data.
