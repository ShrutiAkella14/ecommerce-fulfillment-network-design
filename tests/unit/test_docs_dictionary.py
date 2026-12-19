"""docs/data_dictionary.md against outputs/run_manifest.json (Phase 13): every exported table is documented once, with
its source object, row count and exact column list, so the dictionary cannot drift from the published export."""
import json
import re

import pytest

from hubnet.config import project_root

ROOT = project_root()
SECTION = re.compile(r"^#### `([^`]+)`\n\nSource `([^`]+)` · ([\d,]+) rows · grain: .+?\n\n.+?\n\nColumns: (.+)$", re.M | re.S)


@pytest.fixture(scope="module")
def manifest():
    tables = json.loads((ROOT / "outputs" / "run_manifest.json").read_text(encoding="utf-8"))["tables"]
    return {t["file"]: t for t in tables}


@pytest.fixture(scope="module")
def documented():
    text = (ROOT / "docs" / "data_dictionary.md").read_text(encoding="utf-8")
    blocks = re.split(r"(?m)^(?=#### )", text)[1:]
    found = {}
    for block in blocks:
        m = SECTION.match(block.strip() + "\n")
        assert m, f"unreadable section: {block[:80]!r}"
        name = m[1]
        assert name not in found, f"{name} documented twice"
        found[name] = (m[2], int(m[3].replace(",", "")), re.findall(r"`([^`]+)`", m[4].splitlines()[0]))
    return found


def test_every_exported_table_is_documented(manifest, documented):
    assert sorted(documented) == sorted(manifest), (sorted(set(manifest) - set(documented)),
                                                    sorted(set(documented) - set(manifest)))


def test_source_rows_and_columns_match_the_manifest(manifest, documented):
    for name, (source, rows, columns) in documented.items():
        t = manifest[name]
        assert source == t["source"], name
        assert rows == t["rows"], name
        assert columns == t["columns"], name
