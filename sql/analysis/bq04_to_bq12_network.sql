-- bq04_to_bq12_network.sql
-- BQ04  How concentrated is supply by origin?
-- BQ05  Which lanes cost most in total and per kg?
-- BQ06  Which lanes are slow or late against the promise?
-- BQ09  How does freight scale with distance and weight?
-- BQ10  Which lanes are both expensive and late (exception list)?
-- BQ12  How much demand sits within reach of each candidate hub?
-- Read-only. Base year (Sep 2017 - Aug 2018) unless stated.
-- Run: psql -h localhost -U hubnet -d olist_network -f sql/analysis/bq04_to_bq12_network.sql
-- Techniques: window ranking and cumulative share, NTILE deciles, FILTER pivots,
-- percentile thresholds with a minimum-volume guard, distance-band joins.

\echo '== BQ04a  Origin states by base-year kg =='
SELECT kg_rank AS rk, origin_key AS origin_state, shipments,
       round(kg / 1000, 2) AS tonnes, kg_share_pct, cum_kg_share_pct
FROM bi.v_origin_concentration
WHERE level = 'state'
ORDER BY kg_rank;

\echo '== BQ04b  Sellers by kg decile (decile 1 = heaviest 10% of sellers) =='
SELECT kg_decile, count(*) AS sellers, sum(shipments) AS shipments,
       round(sum(kg_share_pct), 1) AS kg_share_pct
FROM bi.v_origin_concentration
WHERE level = 'seller'
GROUP BY kg_decile
ORDER BY kg_decile;

\echo '== BQ05  Top 15 lanes by freight spend =='
SELECT spend_rank AS rk, lane, shipments, freight_paid, avg_kg_per_shipment,
       freight_per_kg, round(cum_spend_share_pct, 1) AS cum_spend_pct, median_km
FROM bi.v_lane_performance
WHERE spend_rank <= 15
ORDER BY spend_rank;

\echo '== BQ06a  Latest lanes (at least 100 timed shipments) =='
SELECT lane, timed_shipments, late_rate_pct, mean_days_late,
       median_total_days, p90_total_days, median_km
FROM bi.v_lane_performance
WHERE timed_shipments >= 100
ORDER BY late_rate_pct DESC
LIMIT 10;

\echo '== BQ06b  Slowest lanes by median total days (at least 100 timed shipments) =='
SELECT lane, timed_shipments, median_total_days, p90_total_days,
       median_transit_days, late_rate_pct, median_km
FROM bi.v_lane_performance
WHERE timed_shipments >= 100
ORDER BY median_total_days DESC
LIMIT 10;

\echo '== BQ09a  Freight per billable kg (R$): distance band x weight band =='
SELECT distance_band AS band,
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 1) AS "<0.5kg",
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 2) AS "0.5-1",
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 3) AS "1-2",
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 4) AS "2-5",
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 5) AS "5-10",
       max(freight_per_billable_kg) FILTER (WHERE weight_band_order = 6) AS "10+"
FROM bi.v_freight_band
GROUP BY distance_band_order, distance_band
ORDER BY distance_band_order;

\echo '== BQ09b  Median freight per shipment (R$): distance band x weight band =='
SELECT distance_band AS band,
       max(median_freight) FILTER (WHERE weight_band_order = 1) AS "<0.5kg",
       max(median_freight) FILTER (WHERE weight_band_order = 2) AS "0.5-1",
       max(median_freight) FILTER (WHERE weight_band_order = 3) AS "1-2",
       max(median_freight) FILTER (WHERE weight_band_order = 4) AS "2-5",
       max(median_freight) FILTER (WHERE weight_band_order = 5) AS "5-10",
       max(median_freight) FILTER (WHERE weight_band_order = 6) AS "10+"
FROM bi.v_freight_band
GROUP BY distance_band_order, distance_band
ORDER BY distance_band_order;

\echo '== BQ10  Exception lanes: freight/kg >= P90 and late rate >= P75 (>= 30 shipments) =='
SELECT lane, shipments, freight_per_kg, p90_freight_per_kg,
       late_rate_pct, p75_late_rate_pct, median_km, median_total_days
FROM bi.v_lane_exceptions;

\echo '== BQ12  Base-year kg within 300 / 600 / 900 km of each candidate hub (great-circle) =='
WITH reach AS (
    SELECT d.hub_id,
           sum(z.base_year_kg) FILTER (WHERE d.gc_km <= 300) AS kg_300,
           sum(z.base_year_kg) FILTER (WHERE d.gc_km <= 600) AS kg_600,
           sum(z.base_year_kg) FILTER (WHERE d.gc_km <= 900) AS kg_900
    FROM core.dist_hub_cep3 d
    JOIN core.dim_geo_cep3 z ON z.cep3 = d.cep3
    GROUP BY d.hub_id
),
tot AS (SELECT sum(base_year_kg) AS kg FROM core.dim_geo_cep3)
SELECT rank() OVER (ORDER BY r.kg_600 DESC NULLS LAST) AS rk,
       h.hub_id, h.city, h.state, round(100 * h.state_kg_share, 2) AS state_share_pct,
       round(100 * coalesce(r.kg_300, 0) / t.kg, 1) AS pct_kg_300km,
       round(100 * coalesce(r.kg_600, 0) / t.kg, 1) AS pct_kg_600km,
       round(100 * coalesce(r.kg_900, 0) / t.kg, 1) AS pct_kg_900km
FROM core.hub_candidate h
JOIN reach r ON r.hub_id = h.hub_id
CROSS JOIN tot t
ORDER BY rk, h.hub_id;
