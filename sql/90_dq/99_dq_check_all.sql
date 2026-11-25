-- 99_dq_check_all.sql
-- dq.v_check: the single list that `hubnet check` logs = one check view per layer, combined.
-- To add a layer's checks: create dq.v_check_<layer> in a 9x file and add one UNION ALL line here.

CREATE OR REPLACE VIEW dq.v_check AS
SELECT * FROM dq.v_check_stg
UNION ALL
SELECT * FROM dq.v_check_ref
UNION ALL
SELECT * FROM dq.v_check_core
UNION ALL
SELECT * FROM dq.v_check_mart;

COMMENT ON VIEW dq.v_check IS 'All data-quality checks logged by hubnet check (stg + ref + core + mart)';
