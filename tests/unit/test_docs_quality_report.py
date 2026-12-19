"""docs/data_quality_report.md against the check definitions in sql/90_dq (Phase 13): the table of all checks must list
every check with its layer, object, severity and expected count exactly as the SQL defines them, and every count
quoted in the findings table must be one of that check's documented values."""
import re

import pytest

from hubnet.config import project_root

ROOT = project_root()
DOC = ROOT / "docs" / "data_quality_report.md"
LINE = re.compile(r"^\s*\(\s*(\d+),\s*'([A-Z]\d+)',\s*'(\w+)',\s*'([^']+)',\s*'(BLOCK|FLAG|INFO)',(.*)$")
TAIL = re.compile(r",\s*([^,]+?),\s*'(eq|le)'\)\s*[,;]?\s*$")
GATE = "≤ 1% of base-year delivered shipments"


@pytest.fixture(scope="module")
def sql_checks():
    """check number -> (check id, layer, object, severity, expected as printed in the doc)."""
    checks = {}
    for path in sorted((ROOT / "sql" / "90_dq").glob("9[1-4]_dq_checks*.sql")):
        for line in path.read_text(encoding="utf-8").splitlines():
            m = LINE.match(line)
            if not m:
                continue
            t = TAIL.search(line)
            if t and t[2] == "le":
                expected = GATE
            else:
                raw = t[1].replace("::bigint", "").strip() if t else "0"
                expected = f"{int(raw):,}"
            assert int(m[1]) not in checks
            checks[int(m[1])] = (m[2], m[3], m[4], m[5], expected)
    assert len(checks) == 95
    return checks


def doc_rows(heading, columns):
    text = DOC.read_text(encoding="utf-8")
    body = text[text.index(heading):].split("\n## ")[0]
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in body.splitlines()
            if line.startswith("|") and not line.startswith("|---")]
    assert rows and len(rows[0]) == columns
    return rows[1:]


def test_check_table_matches_the_sql(sql_checks):
    rows = doc_rows("## All database checks", 6)
    documented = {int(r[0]): (r[1], r[2], r[3].strip("`"), r[4], r[5]) for r in rows}
    assert len(documented) == len(rows)
    assert documented == sql_checks


def test_findings_quote_documented_counts(sql_checks):
    values = {}
    for check_id, _, obj, _, expected in sql_checks.values():
        values.setdefault(check_id, set()).update({expected, *re.findall(r"vs_(\d+)", obj)})
    plain = {k: {v.replace(",", "") for v in vs} for k, vs in values.items()}
    for issue, count, _ in doc_rows("## What was found", 3):
        ids = re.findall(r"\(([A-Z]\d+)\)", issue)
        assert len(ids) == 1, issue
        if ids[0] == "G2":
            assert count == "at most 1% of base-year shipments" and GATE in values["G2"]
            continue
        for number in re.findall(r"[\d,]+", count):
            assert number.replace(",", "") in plain[ids[0]], (issue, number)
