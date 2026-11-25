-- bq01_pipeline.sql
-- BQ01: Is the pipeline complete and reconciled?
-- Read-only. Reads the audit log through the bi views (Power BI trust page).
-- Run: psql -h localhost -U hubnet -d olist_network -f sql/analysis/bq01_pipeline.sql
-- Technique: GROUP BY with FILTER, a CTE on the latest run.

\echo '== BQ01a  Latest check run: checks and passes by layer =='
SELECT run_id, git_commit, layer,
       count(*)                                  AS checks,
       count(*) FILTER (WHERE status = 'PASS')   AS passed,
       count(*) FILTER (WHERE severity = 'BLOCK') AS block_checks
FROM bi.v_dq_status
GROUP BY run_id, git_commit, layer
ORDER BY layer;

\echo '== BQ01b  Audit history (most recent 10 runs) =='
SELECT run_id, command, git_commit, n_checks, n_failed, status, is_dirty,
       to_char(started_at, 'YYYY-MM-DD HH24:MI') AS started
FROM bi.v_dq_run_history
ORDER BY run_id DESC
LIMIT 10;
