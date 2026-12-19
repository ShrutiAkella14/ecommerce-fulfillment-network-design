# Data-quality report

The pipeline runs 95 data-quality checks on the database and 3 checks on the raw files. Every check compares a count
with a documented expected value, and any difference fails it: a failed BLOCK check stops the pipeline. The full
rebuild of the database from the raw Olist files into an empty database (`hubnet run-all`) passed every check and
reproduced the stored results table for table.

## How the checks work

| Severity | Meaning |
|---|---|
| BLOCK | Must hold, or nothing downstream can be trusted (keys unique, joins complete, totals reconcile). A failure stops the pipeline. |
| FLAG | A known data issue. The rows are kept and flagged, and the models that the issue would distort exclude them. The count must equal the documented count, so a new or changed issue is noticed. |
| INFO | Recorded for the record; no rows are excluded. |

- **Expected values come from profiling the data before any model was built**, and each check passes only if the
  live count equals the expected count (the G2 coverage gate passes at or below its limit).
- **Every run is logged:** `dq.run` holds one row per check run (command, git commit, counts, status) and
  `dq.check_result` one row per check. History survives every rebuild.
- **Every check is proven to fire.** A test builds a small synthetic dataset that passes everything, then proves each
  check in one of three ways: a planted defect that moves only that check, a build that stops with the expected error
  where a constraint enforces the rule, or a temporary change to a derived table that is rolled back
  ([tests/integration/test_dq_fixtures.py](../tests/integration/test_dq_fixtures.py)).
- Rules that must always hold are also database constraints (primary keys, foreign keys, CHECK constraints), so a
  violation makes the build itself fail.

## File checks (at load)

| Check | What it verifies |
|---|---|
| R01 | Each raw table's row count equals the file's data lines. |
| R02 | Each file's header matches the documented column list, spelling included. |
| R03 | Each file's size and SHA-256 equal the values in [config/raw_files.yaml](../config/raw_files.yaml), so a changed download is caught before loading. |

## What was found, and what the pipeline does about it

| Issue (check) | Count | Treatment |
|---|---|---|
| Orders with no items (S04) | 775 | Excluded from shipments; status mix reported. |
| Zero freight on an item (S10) | 383 items | Kept in observed totals; excluded from the freight-model fit. |
| Delivered orders missing a delivery, carrier or approval date (S06) | 8 / 2 / 14 | Excluded from service and timing measures. |
| Timestamps out of order: carrier before purchase, carrier before approval, delivered before carrier (S07) | 166 / 1,359 / 23 | Excluded from time models. Delivered before purchase must be 0 and is. |
| Review IDs repeated; orders with more than one review (S02) | 814 / 547 | One review per order kept (latest answer, then highest ID): the one documented row removal in `stg`. |
| Orders with more than one seller (S15) | 1,278 | Carrier and delivery dates exist only per order, so these are excluded from the transit-time fit and the dispatch measure, and kept for demand and cost. |
| Shipping-limit dates more than 60 days after purchase (S09) | 10 shipments | Excluded from the dispatch measure. |
| Products with missing or zero weight, or missing dimensions (S11) | 2 / 4 / 2 | Category-median weight imputed and flagged; excluded from the model fits. |
| Orders whose payments differ from price + freight by more than R$ 1 (S13) | 249 | Recorded. All other orders agree within R$ 1, which confirms that `freight_value` is the freight the customer paid. |
| Geolocation points outside Brazil (G3) | 47 | Excluded from the postcode centroids. |
| Postcodes used by the data with no coordinates of their own (G2) | at most 1% of base-year shipments | Gate: resolved through the documented fallback order; over 1% stops the pipeline. |

**The data ends early in August 2018.** Customer deliveries stop on 30 August 2018, and late-August orders appear only
if they were delivered fast, so August 2018 is incomplete, unevenly by region. Every time-based analysis therefore
ends in July 2018: analysis window Jan 2017 – Jul 2018, base year Aug 2017 – Jul 2018 (change notes CN-67 to CN-69 in
[decision_log.md](decision_log.md)). Check S17 pins the last month's counts, so a change in the data's end is noticed.

## All database checks

The **Expected** column is the documented count. In checks 101 and above, the count is the difference from the value
named in the check (for example `multi_seller_orders_vs_1278` counts the difference from 1,278), so 0 is expected.
X = reference layer, C = reconciliation between layers, S = staging and core, G = geolocation.

| # | Check | Layer | What is counted | Severity | Expected |
|---|---|---|---|---|---|
| 1 | S01 | stg | `stg.customers.customer_id` | BLOCK | 0 |
| 2 | S01 | stg | `stg.sellers.seller_id` | BLOCK | 0 |
| 3 | S01 | stg | `stg.orders.order_id` | BLOCK | 0 |
| 4 | S01 | stg | `stg.products.product_id` | BLOCK | 0 |
| 5 | S01 | stg | `stg.order_items.(order_id,order_item_id)` | BLOCK | 0 |
| 6 | S01 | stg | `stg.order_payments.(order_id,payment_sequential)` | BLOCK | 0 |
| 7 | S02 | raw | `raw.olist_order_reviews.duplicate_review_id_rows` | FLAG | 814 |
| 8 | S02 | stg | `stg.order_reviews.orders_with_multiple_reviews` | FLAG | 547 |
| 9 | S02 | stg | `stg.order_reviews.reviews_unaccounted_by_dedupe` | BLOCK | 0 |
| 10 | S03 | stg | `stg.order_items.order_id->stg.orders` | BLOCK | 0 |
| 11 | S03 | stg | `stg.order_items.product_id->stg.products` | BLOCK | 0 |
| 12 | S03 | stg | `stg.order_items.seller_id->stg.sellers` | BLOCK | 0 |
| 13 | S03 | stg | `stg.orders.customer_id->stg.customers` | BLOCK | 0 |
| 14 | S03 | stg | `stg.order_payments.order_id->stg.orders` | BLOCK | 0 |
| 15 | S03 | stg | `stg.order_reviews.order_id->stg.orders` | BLOCK | 0 |
| 16 | S04 | stg | `stg.orders.without_items` | FLAG | 775 |
| 17 | S04 | stg | `stg.orders.without_payment` | FLAG | 1 |
| 18 | S05 | stg | `stg.customers.zip_prefix` | BLOCK | 0 |
| 19 | S05 | stg | `stg.sellers.zip_prefix` | BLOCK | 0 |
| 20 | S06 | stg | `stg.orders.flg_delivered_no_date` | FLAG | 8 |
| 21 | S06 | stg | `stg.orders.flg_delivered_no_carrier_date` | FLAG | 2 |
| 22 | S06 | stg | `stg.orders.flg_delivered_no_approval` | FLAG | 14 |
| 23 | S06 | stg | `stg.orders.flg_canceled_with_delivery` | FLAG | 6 |
| 24 | S07 | stg | `stg.orders.flg_carrier_before_purchase` | FLAG | 166 |
| 25 | S07 | stg | `stg.orders.flg_carrier_before_approved` | FLAG | 1,359 |
| 26 | S07 | stg | `stg.orders.flg_delivered_before_carrier` | FLAG | 23 |
| 27 | S07 | stg | `stg.orders.delivered_before_purchase` | BLOCK | 0 |
| 28 | S08 | raw | `raw.olist_orders.estimated_date_with_time_part` | INFO | 0 |
| 29 | S09 | stg | `stg.order_items.flg_shipping_limit_outlier(shipments)` | FLAG | 10 |
| 30 | S10 | stg | `stg.order_items.flg_freight_zero` | FLAG | 383 |
| 31 | S11 | stg | `stg.products.flg_weight_missing` | FLAG | 2 |
| 32 | S11 | stg | `stg.products.flg_weight_zero` | FLAG | 4 |
| 33 | S11 | stg | `stg.products.flg_dims_missing` | FLAG | 2 |
| 34 | S12 | stg | `stg.products.flg_category_missing` | INFO | 610 |
| 35 | S12 | stg | `stg.category_translation.is_manual` | INFO | 2 |
| 36 | S13 | stg | `stg.order_payments.orders_differ_over_1_real` | INFO | 249 |
| 37 | G2 | core | `core.dim_geo_zip.used_prefixes_unresolved` | BLOCK | 0 |
| 38 | G2 | core | `base_year_delivered_shipments.not_prefix_median_both_ends` | BLOCK | ≤ 1% of base-year delivered shipments |
| 39 | G3 | stg | `stg.geolocation.flg_out_of_bounds` | FLAG | 47 |
| 40 | G4 | core | `core.dim_geo_zip.flg_wide_spread(used)` | FLAG | 131 |
| 41 | G5 | core | `core.dim_geo_zip.flg_multi_state(used)` | FLAG | 8 |
| 42 | G5 | core | `core.dim_geo_zip.flg_seller_state_mismatch(used)` | FLAG | 33 |
| 43 | G7 | stg | `stg.geolocation.flg_exact_duplicate` | INFO | 261,831 |
| 101 | X01 | ref | `ref.state_region.row_count_vs_27` | BLOCK | 0 |
| 102 | X01 | ref | `ref.state_region.used_states_unmapped` | BLOCK | 0 |
| 103 | X02 | ref | `ref.price_index.row_count_vs_36` | BLOCK | 0 |
| 104 | X02 | ref | `ref.v_price_basis.base_year_months_missing` | BLOCK | 0 |
| 105 | X03 | ref | `ref.linehaul_tariff.row_count_vs_30` | BLOCK | 0 |
| 106 | X03 | ref | `ref.linehaul_tariff.band_gaps` | BLOCK | 0 |
| 107 | X03 | ref | `ref.v_linehaul_tariff_base_year.bands_not_deflated` | BLOCK | 0 |
| 108 | X04 | ref | `ref.warehouse_rent.model_roles_vs_3` | BLOCK | 0 |
| 109 | X04 | ref | `ref.v_warehouse_rent_base_year.incomplete_quarters` | BLOCK | 0 |
| 201 | C01 | core | `core.fact_order.rows_vs_stg` | BLOCK | 0 |
| 202 | C01 | core | `core.fact_order_item.rows_vs_stg` | BLOCK | 0 |
| 203 | C01 | core | `core.fact_order_item.price_cents_vs_stg` | BLOCK | 0 |
| 204 | C01 | core | `core.fact_order_item.freight_cents_vs_stg` | BLOCK | 0 |
| 205 | C01 | core | `core.dim_product.rows_vs_stg` | BLOCK | 0 |
| 206 | C01 | core | `core.dim_customer.rows_vs_stg` | BLOCK | 0 |
| 207 | C01 | core | `core.dim_seller.rows_vs_stg` | BLOCK | 0 |
| 208 | C01 | core | `core.fact_shipment.rows_vs_order_seller_pairs` | BLOCK | 0 |
| 209 | C01 | core | `core.fact_shipment.units_vs_items` | BLOCK | 0 |
| 210 | C01 | core | `core.fact_shipment.freight_cents_vs_items` | BLOCK | 0 |
| 211 | C01 | core | `core.fact_shipment.flows_vs_base_year_delivered_minus_excluded` | BLOCK | 0 |
| 212 | C01 | core | `core.dim_geo_cep3.kg_grams_vs_flows` | BLOCK | 0 |
| 213 | C01 | core | `core.origin_gateway.kg_grams_vs_flows` | BLOCK | 0 |
| 221 | C04 | core | `core.fact_shipment.zero_km_between_different_zips` | BLOCK | 0 |
| 222 | C04 | core | `core.dist_origin_hub.missing_pairs` | BLOCK | 0 |
| 223 | C04 | core | `core.dist_hub_cep3.missing_pairs` | BLOCK | 0 |
| 224 | C04 | core | `core.dist_origin_cep3.missing_pairs` | BLOCK | 0 |
| 231 | S14 | core | `core.fact_order_item.shipments_with_2plus_deadlines` | BLOCK | 0 |
| 241 | S15 | core | `core.fact_order.multi_seller_orders_vs_1278` | FLAG | 0 |
| 242 | S15 | core | `core.fact_shipment.multi_seller_in_transit_fit_or_dispatch` | FLAG | 0 |
| 251 | S16 | core | `core.fact_shipment.flows_outside_base_year` | FLAG | 0 |
| 252 | S16 | core | `core.fact_shipment.fits_outside_analysis_window` | FLAG | 0 |
| 261 | S17 | core | `core.fact_order.last_month_shipped_vs_60` | FLAG | 0 |
| 262 | S17 | core | `core.fact_order.last_month_delivered_vs_6159` | FLAG | 0 |
| 271 | S18 | core | `core.hub_candidate.city_label_other_characters` | INFO | 0 |
| 301 | C02 | mart | `mart.demand_monthly_region.shipments_vs_core` | BLOCK | 0 |
| 302 | C02 | mart | `mart.demand_monthly_region.freight_cents_vs_core` | BLOCK | 0 |
| 303 | C02 | mart | `mart.demand_monthly_state.shipments_vs_region` | BLOCK | 0 |
| 304 | C02 | mart | `mart.demand_monthly_region.grid_rows_missing` | BLOCK | 0 |
| 305 | C02 | mart | `mart.lane_state_base_year.shipments_vs_core` | BLOCK | 0 |
| 306 | C02 | mart | `mart.lane_state_base_year.freight_cents_vs_core` | BLOCK | 0 |
| 307 | C02 | mart | `mart.lane_state_base_year.cum_share_not_100` | BLOCK | 0 |
| 308 | C02 | mart | `mart.service_monthly_region.delivered_vs_core` | BLOCK | 0 |
| 309 | C02 | mart | `mart.seller_dispatch.measured_vs_core` | BLOCK | 0 |
| 310 | C02 | mart | `mart.late_vs_review.orders_vs_core` | BLOCK | 0 |
| 311 | C02 | mart | `mart.origin_concentration.state_kg_grams_vs_flows` | BLOCK | 0 |
| 312 | C02 | mart | `mart.origin_concentration.seller_kg_grams_vs_flows` | BLOCK | 0 |
| 313 | C02 | mart | `mart.freight_band.shipments_vs_core` | BLOCK | 0 |
| 321 | C03 | mart | `mart.od_flow_base_year.shipments_vs_flows` | BLOCK | 0 |
| 322 | C03 | mart | `mart.od_flow_base_year.kg_grams_vs_flows` | BLOCK | 0 |
| 323 | C03 | mart | `mart.od_flow_base_year.billable_kg_grams_vs_flows` | BLOCK | 0 |
| 324 | C03 | mart | `mart.od_flow_base_year.commodities_vs_core_pairs` | BLOCK | 0 |
| 325 | C03 | mart | `mart.shipment_model_frame.rows_vs_core_fit_shipments` | BLOCK | 0 |
