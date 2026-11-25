-- 98_dq_bi_views.sql
-- bi views over the data-quality audit log (Phase 5, step 7g; BQ01).
-- They live in 90_dq because dq.run and dq.check_result are created by 90_dq_tables.sql,
-- which runs after the 60_bi layer; on a fresh database a bi view over them would fail.
--   bi.v_dq_run_history  every run: when, which command, which git commit, how many
--                        checks, how many failed (the "Can you trust these numbers?" page)
--   bi.v_dq_status       BQ01: every check of the latest 'check' run, with its run's commit

DROP VIEW IF EXISTS bi.v_dq_run_history CASCADE;
CREATE VIEW bi.v_dq_run_history AS
SELECT run_id, command, git_commit, started_at, finished_at,
       n_checks, n_failed, status,
       git_commit LIKE '%-dirty' AS is_dirty
FROM dq.run;

DROP VIEW IF EXISTS bi.v_dq_status CASCADE;
CREATE VIEW bi.v_dq_status AS
WITH latest AS (
    SELECT max(run_id) AS run_id FROM dq.run WHERE command = 'check'
)
SELECT r.run_id, r.git_commit, r.started_at,
       c.check_id, c.layer, c.object, c.severity,
       c.rows_checked, c.rows_failed, c.threshold, c.status
FROM latest l
JOIN dq.run r          ON r.run_id = l.run_id
JOIN dq.check_result c ON c.run_id = l.run_id;
