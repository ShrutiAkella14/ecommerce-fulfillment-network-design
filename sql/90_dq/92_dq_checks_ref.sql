-- 92_dq_checks_ref.sql
-- dq.v_check_ref: structural checks on the external reference data (D5-D7). All BLOCK: rows_failed must equal 0.
-- X01 state_region, X02 price_index, X03 linehaul_tariff, X04 warehouse_rent. Same columns as dq.v_check_stg.

CREATE OR REPLACE VIEW dq.v_check_ref AS
WITH m AS (
    SELECT (SELECT count(*) FROM ref.state_region)                                          AS states,
           (SELECT count(DISTINCT state) FROM core.dim_geo_zip WHERE is_used)                AS used_states,
           (SELECT count(*) FROM (SELECT DISTINCT state FROM core.dim_geo_zip WHERE is_used) z
            WHERE NOT EXISTS (SELECT 1 FROM ref.state_region r WHERE r.state = z.state))     AS unmapped_states,
           (SELECT count(*) FROM ref.price_index)                                           AS ipca_months,
           (SELECT n_months FROM ref.v_price_basis)                                         AS basis_months,
           (SELECT count(*) FROM ref.linehaul_tariff)                                       AS tariff_bands,
           (SELECT count(*) FROM (SELECT km_from, lag(km_to) OVER (ORDER BY km_from) AS prev_to
                                  FROM ref.linehaul_tariff) t
            WHERE km_from <> prev_to + 1)                                                   AS tariff_gaps,
           (SELECT count(*) FROM ref.v_linehaul_tariff_base_year)                           AS tariff_deflated,
           (SELECT count(*) FROM ref.warehouse_rent)                                        AS rent_obs,
           (SELECT count(*) FROM ref.warehouse_rent WHERE model_role IS NOT NULL)           AS rent_roles,
           (SELECT count(*) FROM ref.v_warehouse_rent_base_year WHERE n_months <> 3)        AS rent_bad_quarters
)
SELECT v.seq, v.check_id, v.layer, v.object, v.severity, v.rows_checked, v.rows_failed,
       '= 0'::text AS threshold,
       CASE WHEN v.rows_failed = 0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM m,
LATERAL (VALUES
    (101, 'X01', 'ref', 'ref.state_region.row_count_vs_27',                 'BLOCK', m.states,       abs(m.states - 27)),
    (102, 'X01', 'ref', 'ref.state_region.used_states_unmapped',            'BLOCK', m.used_states,  m.unmapped_states),
    (103, 'X02', 'ref', 'ref.price_index.row_count_vs_36',                  'BLOCK', m.ipca_months,  abs(m.ipca_months - 36)),
    (104, 'X02', 'ref', 'ref.v_price_basis.base_year_months_missing',       'BLOCK', 12::bigint,     12 - m.basis_months),
    (105, 'X03', 'ref', 'ref.linehaul_tariff.row_count_vs_30',              'BLOCK', m.tariff_bands, abs(m.tariff_bands - 30)),
    (106, 'X03', 'ref', 'ref.linehaul_tariff.band_gaps',                    'BLOCK', m.tariff_bands, m.tariff_gaps),
    (107, 'X03', 'ref', 'ref.v_linehaul_tariff_base_year.bands_not_deflated', 'BLOCK', m.tariff_bands, m.tariff_bands - m.tariff_deflated),
    (108, 'X04', 'ref', 'ref.warehouse_rent.model_roles_vs_3',              'BLOCK', m.rent_obs,     abs(m.rent_roles - 3)),
    (109, 'X04', 'ref', 'ref.v_warehouse_rent_base_year.incomplete_quarters', 'BLOCK', m.rent_obs,   m.rent_bad_quarters)
) AS v (seq, check_id, layer, object, severity, rows_checked, rows_failed);

COMMENT ON VIEW dq.v_check_ref IS 'Structural BLOCK checks on ref tables (X01-X04)';
