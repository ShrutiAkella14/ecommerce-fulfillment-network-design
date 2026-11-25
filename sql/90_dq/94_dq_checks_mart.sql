-- 94_dq_checks_mart.sql
-- dq.v_check_mart: checks on the mart layer (Phase 5, step 7f). Same columns as the
-- other check views. rows_failed must equal 0 for PASS.
--   C02  every mart total equals core for the same filter (spec Sec. 6)
--   C03  the MILP input mart.od_flow_base_year equals the base-year flows in core
-- Money gaps are in cents and kg gaps in grams, so a gap is an integer count.

CREATE OR REPLACE VIEW dq.v_check_mart AS
WITH m AS (
    SELECT
      (SELECT count(*) FROM core.fact_shipment s JOIN core.fact_order o ON o.order_id = s.order_id
        WHERE s.is_analysis_window AND o.order_status NOT IN ('canceled', 'unavailable'))  AS core_demand_shipments,
      (SELECT coalesce(sum(s.freight_paid), 0) FROM core.fact_shipment s
         JOIN core.fact_order o ON o.order_id = s.order_id
        WHERE s.is_analysis_window AND o.order_status NOT IN ('canceled', 'unavailable'))  AS core_demand_freight,
      (SELECT coalesce(sum(shipments), 0) FROM mart.demand_monthly_region)    AS dmr_shipments,
      (SELECT coalesce(sum(freight_paid), 0) FROM mart.demand_monthly_region) AS dmr_freight,
      (SELECT coalesce(sum(shipments), 0) FROM mart.demand_monthly_state)     AS dms_shipments,
      (SELECT count(*) FROM mart.demand_monthly_region)                       AS dmr_rows,
      (SELECT count(DISTINCT month_start) FROM core.dim_date WHERE is_analysis_window) AS n_months,
      (SELECT count(DISTINCT region_code) FROM core.dim_state)                AS n_regions,
      (SELECT count(*) FROM core.fact_shipment WHERE is_delivered AND is_base_year)        AS core_by_shipments,
      (SELECT coalesce(sum(freight_paid), 0) FROM core.fact_shipment
        WHERE is_delivered AND is_base_year)                                  AS core_by_freight,
      (SELECT coalesce(sum(shipments), 0) FROM mart.lane_state_base_year)     AS lane_shipments,
      (SELECT coalesce(sum(freight_paid), 0) FROM mart.lane_state_base_year)  AS lane_freight,
      (SELECT coalesce(max(cum_spend_share_pct), 100) FROM mart.lane_state_base_year) AS lane_max_cum,
      (SELECT count(*) FROM core.fact_order o JOIN core.dim_date d ON d.date_key = o.purchase_date
        WHERE d.is_analysis_window AND o.include_in_service)                  AS core_service_orders,
      (SELECT coalesce(sum(delivered_orders), 0) FROM mart.service_monthly_region) AS svc_delivered,
      (SELECT count(*) FROM core.fact_shipment
        WHERE is_analysis_window AND dispatch_on_time IS NOT NULL)            AS core_dispatch,
      (SELECT coalesce(sum(shipments_measured), 0) FROM mart.seller_dispatch) AS mart_dispatch,
      (SELECT count(*) FROM core.fact_order o
         JOIN core.fact_review r ON r.order_id = o.order_id
         JOIN core.dim_date d    ON d.date_key = o.purchase_date
        WHERE o.include_in_service AND d.is_analysis_window)                  AS core_reviewed,
      (SELECT coalesce(sum(orders), 0) FROM mart.late_vs_review)              AS mart_reviewed,
      (SELECT count(*) FROM core.fact_shipment WHERE include_in_flows)        AS flows,
      (SELECT coalesce(sum(actual_kg), 0) FROM core.fact_shipment WHERE include_in_flows)   AS flows_kg,
      (SELECT coalesce(sum(billable_kg), 0) FROM core.fact_shipment WHERE include_in_flows) AS flows_billable_kg,
      (SELECT count(*) FROM (SELECT DISTINCT origin_state, dest_cep3
                             FROM core.fact_shipment WHERE include_in_flows) p)           AS flow_pairs,
      (SELECT coalesce(sum(kg), 0) FROM mart.origin_concentration WHERE level = 'state')  AS oc_state_kg,
      (SELECT coalesce(sum(kg), 0) FROM mart.origin_concentration WHERE level = 'seller') AS oc_seller_kg,
      (SELECT count(*) FROM core.fact_shipment
        WHERE include_in_freight_fit AND is_base_year)                        AS core_band_shipments,
      (SELECT coalesce(sum(shipments), 0) FROM mart.freight_band)             AS band_shipments,
      (SELECT count(*) FROM mart.od_flow_base_year)                           AS od_rows,
      (SELECT coalesce(sum(shipments), 0) FROM mart.od_flow_base_year)        AS od_shipments,
      (SELECT coalesce(sum(actual_kg), 0) FROM mart.od_flow_base_year)        AS od_kg,
      (SELECT coalesce(sum(billable_kg), 0) FROM mart.od_flow_base_year)      AS od_billable_kg,
      (SELECT count(*) FROM core.fact_shipment
        WHERE include_in_freight_fit OR include_in_transit_fit)               AS core_fit_shipments,
      (SELECT count(*) FROM mart.shipment_model_frame)                        AS frame_rows
)
SELECT v.seq, v.check_id, v.layer, v.object, v.severity, v.rows_checked, v.rows_failed,
       '= 0'::text AS threshold,
       CASE WHEN v.rows_failed = 0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM m,
LATERAL (VALUES
    (301, 'C02', 'mart', 'mart.demand_monthly_region.shipments_vs_core',        'BLOCK', m.core_demand_shipments, abs(m.dmr_shipments - m.core_demand_shipments)),
    (302, 'C02', 'mart', 'mart.demand_monthly_region.freight_cents_vs_core',    'BLOCK', m.core_demand_shipments, round(abs(m.dmr_freight - m.core_demand_freight) * 100)::bigint),
    (303, 'C02', 'mart', 'mart.demand_monthly_state.shipments_vs_region',       'BLOCK', m.dmr_shipments,         abs(m.dms_shipments - m.dmr_shipments)),
    (304, 'C02', 'mart', 'mart.demand_monthly_region.grid_rows_missing',        'BLOCK', m.n_months * m.n_regions, abs(m.dmr_rows - m.n_months * m.n_regions)),
    (305, 'C02', 'mart', 'mart.lane_state_base_year.shipments_vs_core',         'BLOCK', m.core_by_shipments,     abs(m.lane_shipments - m.core_by_shipments)),
    (306, 'C02', 'mart', 'mart.lane_state_base_year.freight_cents_vs_core',     'BLOCK', m.core_by_shipments,     round(abs(m.lane_freight - m.core_by_freight) * 100)::bigint),
    (307, 'C02', 'mart', 'mart.lane_state_base_year.cum_share_not_100',         'BLOCK', m.lane_shipments,        round(abs(m.lane_max_cum - 100) * 10000)::bigint),
    (308, 'C02', 'mart', 'mart.service_monthly_region.delivered_vs_core',       'BLOCK', m.core_service_orders,   abs(m.svc_delivered - m.core_service_orders)),
    (309, 'C02', 'mart', 'mart.seller_dispatch.measured_vs_core',               'BLOCK', m.core_dispatch,         abs(m.mart_dispatch - m.core_dispatch)),
    (310, 'C02', 'mart', 'mart.late_vs_review.orders_vs_core',                  'BLOCK', m.core_reviewed,         abs(m.mart_reviewed - m.core_reviewed)),
    (311, 'C02', 'mart', 'mart.origin_concentration.state_kg_grams_vs_flows',   'BLOCK', m.flows,                 round(abs(m.oc_state_kg - m.flows_kg) * 1000)::bigint),
    (312, 'C02', 'mart', 'mart.origin_concentration.seller_kg_grams_vs_flows',  'BLOCK', m.flows,                 round(abs(m.oc_seller_kg - m.flows_kg) * 1000)::bigint),
    (313, 'C02', 'mart', 'mart.freight_band.shipments_vs_core',                 'BLOCK', m.core_band_shipments,   abs(m.band_shipments - m.core_band_shipments)),
    (321, 'C03', 'mart', 'mart.od_flow_base_year.shipments_vs_flows',           'BLOCK', m.flows,                 abs(m.od_shipments - m.flows)),
    (322, 'C03', 'mart', 'mart.od_flow_base_year.kg_grams_vs_flows',            'BLOCK', m.flows,                 round(abs(m.od_kg - m.flows_kg) * 1000)::bigint),
    (323, 'C03', 'mart', 'mart.od_flow_base_year.billable_kg_grams_vs_flows',   'BLOCK', m.flows,                 round(abs(m.od_billable_kg - m.flows_billable_kg) * 1000)::bigint),
    (324, 'C03', 'mart', 'mart.od_flow_base_year.commodities_vs_core_pairs',    'BLOCK', m.flow_pairs,            abs(m.od_rows - m.flow_pairs)),
    (325, 'C03', 'mart', 'mart.shipment_model_frame.rows_vs_core_fit_shipments','BLOCK', m.core_fit_shipments,    abs(m.frame_rows - m.core_fit_shipments))
) AS v (seq, check_id, layer, object, severity, rows_checked, rows_failed);

COMMENT ON VIEW dq.v_check_mart IS 'Mart-layer checks: C02 (marts = core) and C03 (MILP flows = core flows)';
