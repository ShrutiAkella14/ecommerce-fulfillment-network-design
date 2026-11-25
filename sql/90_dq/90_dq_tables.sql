-- 90_dq_tables.sql
-- Data-quality audit log (CN-14). CREATE ... IF NOT EXISTS: `hubnet build-sql` never wipes the history.
-- dq.run: one row per `hubnet load` / `hubnet check` run. dq.check_result: one row per check per run (frozen spec columns).
-- Changing these tables later needs an explicit ALTER: IF NOT EXISTS does not modify an existing table.

CREATE TABLE IF NOT EXISTS dq.run (
    run_id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    command         text        NOT NULL CHECK (command IN ('load', 'check')),
    git_commit      text,
    hubnet_version  text        NOT NULL,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    n_checks        integer,
    n_failed        integer,
    status          text        CHECK (status IN ('PASS', 'FAIL'))
);

CREATE TABLE IF NOT EXISTS dq.check_result (
    run_id        bigint      NOT NULL REFERENCES dq.run (run_id),
    check_id      text        NOT NULL,
    layer         text        NOT NULL CHECK (layer IN ('raw', 'stg', 'ref', 'core', 'mart', 'model', 'bi')),
    object        text        NOT NULL,
    severity      text        NOT NULL CHECK (severity IN ('BLOCK', 'FLAG', 'INFO')),
    rows_checked  bigint,
    rows_failed   bigint,
    threshold     text        NOT NULL,
    status        text        NOT NULL CHECK (status IN ('PASS', 'FAIL')),
    checked_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, check_id, object)
);

COMMENT ON TABLE dq.run IS 'One row per hubnet load / hubnet check run, with git commit and overall status';
COMMENT ON TABLE dq.check_result IS 'One row per data-quality check per run (R, S, G checks); never wiped by build-sql';

-- Migration 2026-11-25: allow layers 'ref' and 'bi' in an EXISTING dq.check_result (IF NOT EXISTS above does not alter it).
-- Idempotent: safe to run on every build and every `hubnet check`.
ALTER TABLE dq.check_result DROP CONSTRAINT IF EXISTS check_result_layer_check;
ALTER TABLE dq.check_result ADD CONSTRAINT check_result_layer_check
    CHECK (layer IN ('raw', 'stg', 'ref', 'core', 'mart', 'model', 'bi'));
