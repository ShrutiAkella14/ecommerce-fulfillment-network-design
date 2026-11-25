"""Unit tests for hubnet.dq (no database needed)."""
import re

from hubnet.config import project_root
from hubnet.dq import CheckRow, DataQualityError, git_commit


def _row(check_id, status):
    return CheckRow(check_id, "stg", f"obj_{check_id}", "FLAG", 10, 1, "= 1", status)


def test_error_message_names_only_failed_checks():
    err = DataQualityError(7, [_row("S01", "PASS"), _row("S10", "FAIL")])
    assert err.run_id == 7
    assert "1 of 2 checks FAILED" in str(err)
    assert "S10 obj_S10" in str(err)
    assert "S01" not in str(err)


def test_git_commit_outside_a_repository_is_none(tmp_path):
    assert git_commit(tmp_path) is None


def test_git_commit_in_project_is_short_hash():
    assert re.fullmatch(r"[0-9a-f]{7,}(-dirty)?", git_commit(project_root()))


def test_raw_check_rows_map_pass_and_fail():
    from types import SimpleNamespace

    from hubnet.dq import raw_check_rows

    rows = raw_check_rows([
        SimpleNamespace(check_id="R01", table="olist_orders", passed=True, detail="99441 = 99441"),
        SimpleNamespace(check_id="R03", table="olist_sellers", passed=False, detail="sha256 differs"),
    ])
    assert [(r.object, r.severity, r.rows_failed, r.threshold, r.status) for r in rows] == [
        ("raw.olist_orders", "BLOCK", 0, "99441 = 99441", "PASS"),
        ("raw.olist_sellers", "BLOCK", 1, "sha256 differs", "FAIL"),
    ]
