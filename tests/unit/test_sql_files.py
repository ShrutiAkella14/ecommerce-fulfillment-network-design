"""Static checks on the SQL build files (no database needed)."""
import re

from hubnet.config import project_root
from hubnet.sqlrun import build_plan

DROP = re.compile(r"^\s*DROP\s+(?:TABLE|VIEW|MATERIALIZED\s+VIEW)\s+IF\s+EXISTS\s+[^;]+;", re.IGNORECASE | re.MULTILINE)


def test_every_rebuild_drop_cascades():
    """A rebuild must work on an existing database: dependent views are dropped, then recreated later in the build."""
    root = project_root()
    files = build_plan(root) + [root / "sql" / "10_raw" / "10_raw_tables.sql"]
    offenders = [
        f"{path.name}: {m.group(0).strip()}"
        for path in files
        for m in DROP.finditer(path.read_text(encoding="utf-8"))
        if not m.group(0).rstrip(";").rstrip().upper().endswith("CASCADE")
    ]
    assert offenders == []
