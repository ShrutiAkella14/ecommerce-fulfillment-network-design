"""Notebooks (Phase 11, step 19j): committed without outputs; 02 and 03 read only the committed export (no
database), and running their code cells passes the findings checks, so a quoted number cannot go stale silently.
The cells run in-process with matplotlib's Agg backend; the % magic lines are skipped."""
import json
import re
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import pytest

from hubnet.config import project_root

matplotlib.use("Agg")
NOTEBOOKS = project_root(Path(__file__).parent) / "notebooks"
OFFLINE = ["02_freight_transit_forecast_models.ipynb", "03_network_design_results.ipynb"]


def _cells(name: str, kind: str) -> list[str]:
    nb = json.loads((NOTEBOOKS / name).read_text(encoding="utf-8"))
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == kind]


@pytest.mark.parametrize("path", sorted(NOTEBOOKS.glob("*.ipynb")), ids=lambda p: p.name)
def test_notebooks_are_committed_without_outputs(path):
    nb = json.loads(path.read_text(encoding="utf-8"))
    code = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert code and all(c["outputs"] == [] and c["execution_count"] is None for c in code)
    assert nb["metadata"]["kernelspec"]["name"] == "hubnet"


@pytest.mark.parametrize("name", OFFLINE)
def test_offline_notebooks_read_only_the_export(name):
    source = "\n".join(_cells(name, "code"))
    assert "fg.load_tables(OUT, NAMES)" in source
    for forbidden in ("hubnet import db", "hubnet.db", "hubnet import bi", "read_view", "read_sql", "psycopg"):
        assert forbidden not in source


@pytest.mark.parametrize("name", OFFLINE)
def test_findings_are_tagged_and_checked(name):
    findings = _cells(name, "markdown")[-1]
    numbered = [line for line in findings.splitlines() if re.match(r"\d+\. ", line)]
    assert numbered and all(any(tag in line for tag in ("[Modeled]", "[Scenario]", "[Forecast]")) for line in numbered)
    assert "assert not stale" in _cells(name, "code")[-1]


@pytest.mark.parametrize("name", OFFLINE)
def test_code_cells_run_and_every_quoted_number_matches(name, capsys):
    namespace: dict = {}
    try:
        for i, src in enumerate(_cells(name, "code")):
            code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("%"))
            exec(compile(code, f"{name} cell {i}", "exec"), namespace)
    finally:
        plt.close("all")
    assert "All quoted numbers match the committed export." in capsys.readouterr().out
