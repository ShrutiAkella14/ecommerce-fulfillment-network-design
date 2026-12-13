"""hubnet export (Phase 11, step 19f): frozen-run list, deterministic CSV cells and files, reference and run
checks, manifest comparison, the CLI. The database part runs in tests/integration/test_export_store.py."""
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from hubnet import export as ex
from hubnet.__main__ import build_parser, main
from hubnet.config import project_root

ROOT = project_root(Path(__file__).parent)


def _write_runs(root: Path, text: str) -> Path:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "final_runs.yaml").write_text(text, encoding="utf-8")
    return root


ALL = "".join(f"  - {{run_id: {i + 1}, command: {c}, role: r{i}}}\n" for i, c in enumerate(ex.COMMANDS))


def test_the_repository_list_is_valid_and_complete():
    runs = ex.load_final_runs(ROOT)
    assert [(r.run_id, r.command) for r in runs] == [
        (116, "fit-freight"), (117, "fit-transit"), (191, "forecast"), (614, "sensitivity"), (615, "scenarios"),
        (616, "sensitivity"), (858, "no-speedup"), (883, "inputs"), (908, "kpis")]
    assert all(r.role for r in runs)


@pytest.mark.parametrize("text, message", [
    (None, "not found"),
    ("runs: []\n", "non-empty list"),
    ("runs:\n  - {run_id: 1, command: inputs}\n", "exactly run_id, command and role"),
    ("runs:\n  - {run_id: 0, command: inputs, role: x}\n", "positive integer"),
    ("runs:\n  - {run_id: true, command: inputs, role: x}\n", "positive integer"),
    ("runs:\n  - {run_id: 1, command: optimize, role: x}\n", "unknown command 'optimize'"),
    ("runs:\n  - {run_id: 1, command: inputs, role: ' '}\n", "non-empty text"),
    ("runs:\n" + ALL + "  - {run_id: 1, command: kpis, role: again}\n", "listed twice"),
    ("runs:\n" + ALL.replace("command: kpis", "command: scenarios"), "no run for kpis"),
])
def test_bad_lists_are_refused(tmp_path, text, message):
    if text is not None:
        _write_runs(tmp_path, text)
    with pytest.raises(ex.ExportError, match=message):
        ex.load_final_runs(tmp_path)


def test_runs_come_back_sorted_by_id(tmp_path):
    _write_runs(tmp_path, "runs:\n" + "".join(reversed(ALL.splitlines(keepends=True))))
    assert [r.run_id for r in ex.load_final_runs(tmp_path)] == list(range(1, len(ex.COMMANDS) + 1))


@pytest.mark.parametrize("value, text", [
    (None, ""), (True, "true"), (False, "false"), (3, "3"), (0.1, "0.1"), (1 / 3, "0.3333333333333333"),
    (1e-07, "1e-07"), (float("nan"), "NaN"), (float("inf"), "Infinity"), (float("-inf"), "-Infinity"),
    (Decimal("12.3400"), "12.3400"), (Decimal("1E+2"), "100"), (date(2018, 9, 1), "2018-09-01"),
    (datetime(2026, 12, 5, 4, 3, 2, tzinfo=timezone.utc), "2026-12-05T04:03:02+00:00"), ("SP", "SP"),
])
def test_cells_are_deterministic_text(value, text):
    assert ex.cell(value) == text


def test_csv_bytes_quote_only_when_needed_and_use_lf():
    data = ex.csv_bytes(["a", "b"], [("x,y", None), ('say "hi"', 1.5)])
    assert data == b'a,b\n"x,y",\n"say ""hi""",1.5\n'


def test_rows_sort_by_key_with_nulls_last():
    rows = [("b", 2), (None, 1), ("a", 3), ("a", None)]
    rows.sort(key=ex._sort_key([0, 1]))
    assert rows == [("a", 3), ("a", None), ("b", 2), (None, 1)]


def test_check_runs_names_every_problem():
    final = [ex.FinalRun(1, "inputs", "x"), ex.FinalRun(2, "scenarios", "y"), ex.FinalRun(3, "kpis", "z"),
             ex.FinalRun(4, "forecast", "w")]
    stored = {2: {"command": "sensitivity", "status": "PASS"}, 3: {"command": "kpis", "status": "FAIL"},
              4: {"command": "forecast", "status": None}}
    assert ex.check_runs(stored, final) == [
        "run 1 (inputs) is not in model.run", "run 2 is a sensitivity run, not scenarios",
        "run 3 (kpis) is FAIL, not PASS", "run 4 (forecast) is unfinished, not PASS"]


def _t(source, columns, rows):
    return ex.TableData(source, tuple(columns), tuple(map(tuple, rows)))


def test_referenced_runs_reads_run_columns_and_run_id_snapshot_rows():
    tables = [
        _t("model.scenario_kpi", ["run_id", "source_run_id", "x"], [(908, 615, 1), (908, 858, 2)]),
        _t("model.network_input", ["run_id", "freight_run_id", "transit_run_id"], [(883, 116, None)]),
        _t("model.param_snapshot", ["run_id", "param_key", "value", "unit"],
           [(615, "source_run.fit-freight", 116.0, "run_id"), (615, "hub.rent", 20.36, "BRL/m2/month")]),
    ]
    assert ex.referenced_runs(tables) == {
        615: {"model.scenario_kpi.source_run_id"}, 858: {"model.scenario_kpi.source_run_id"},
        116: {"model.network_input.freight_run_id", "model.param_snapshot source_run.fit-freight"}}


def test_status_counts_per_model_table_and_run():
    tables = [_t("model.scenario_summary", ["run_id", "scenario_id", "status"],
                 [(615, "a", "Optimal"), (615, "b", "NotSolved"), (858, "a", "Optimal"), (615, "c", "Optimal")]),
              _t("mart.x", ["status"], [("y",)]), _t("model.run", ["run_id", "status"], [(615, "PASS")])]
    assert ex.status_counts(tables) == {
        "model.scenario_summary": {"615": {"NotSolved": 1, "Optimal": 2}, "858": {"Optimal": 1}},
        "model.run": {"615": {"PASS": 1}}}


def _export(rows=(("a", 1),), now=None):
    t = _t("model.demo", ["k", "v"], rows)
    files = {t.file: ex.csv_bytes(t.columns, t.rows)}
    manifest = {"schema_version": 1, "export": {"exported_at": now or "2026-12-12T00:00:00+00:00", "commit": "abc"},
                "runs": [{"run_id": 116}, {"run_id": 908}],
                "tables": [{"file": t.file, "rows": len(t.rows), "sha256": ex._sha(files[t.file])}]}
    return ex.Export([t], files, manifest)


def test_write_then_compare_is_clean_and_ignores_only_the_export_block(tmp_path):
    ex.write_export(_export(), tmp_path)
    assert (tmp_path / "tables" / "model_demo.csv").read_bytes() == b"k,v\na,1\n"
    assert ex.compare_export(_export(now="2027-01-01T00:00:00+00:00"), tmp_path) == []
    assert ex.compare_export(_export(rows=(("a", 2),)), tmp_path) == [
        "model_demo.csv: content differs", "run_manifest.json: 'tables' differs"]


def test_compare_reports_missing_and_extra_files(tmp_path):
    ex.write_export(_export(), tmp_path)
    (tmp_path / "tables" / "model_old.csv").write_bytes(b"x\n")
    (tmp_path / "run_manifest.json").unlink()
    assert ex.compare_export(_export(), tmp_path) == [
        "model_old.csv: on disk but not produced by this export", "run_manifest.json: missing"]
    (tmp_path / "tables" / "model_demo.csv").unlink()
    assert "model_demo.csv: missing in" in ex.compare_export(_export(), tmp_path)[0]


def test_write_removes_stale_csvs_only(tmp_path):
    (tmp_path / "tables").mkdir()
    (tmp_path / "tables" / "model_gone.csv").write_bytes(b"x\n")
    (tmp_path / "tables" / "notes.txt").write_bytes(b"keep\n")
    ex.write_export(_export(), tmp_path)
    assert sorted(p.name for p in (tmp_path / "tables").iterdir()) == ["model_demo.csv", "notes.txt"]


def test_manifest_bytes_are_sorted_ascii_json_with_final_lf():
    data = ex.manifest_bytes({"b": 1, "a": "S\u00e3o Paulo"})
    assert data == b'{\n  "a": "S\\u00e3o Paulo",\n  "b": 1\n}\n'


def test_git_state_without_git_is_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "_git", lambda root, *args: None)
    assert ex.git_state(tmp_path) == (None, None)


def test_git_state_excludes_outputs(monkeypatch):
    calls = []

    def fake(root, *args):
        calls.append(args)
        return "abc1234" if args[0] == "rev-parse" else ""
    monkeypatch.setattr(ex, "_git", fake)
    assert ex.git_state(ROOT) == ("abc1234", True)
    assert calls[1][-1] == ":(exclude)outputs"


def test_config_hashes_normalise_line_ends(tmp_path):
    _write_runs(tmp_path, "runs: []\n")
    lf = ex.config_hashes(tmp_path)
    (tmp_path / "config" / "final_runs.yaml").write_bytes(b"runs: []\r\n")
    assert ex.config_hashes(tmp_path) == lf and list(lf) == ["config/final_runs.yaml"]


def test_export_lines():
    exp = _export()
    assert ex.export_lines(exp)[-2:] == ["model_demo.csv                               1",
                                         "1 tables, 1 rows; runs 116, 908"]


def test_parser_has_export_with_check():
    assert build_parser().parse_args(["export"]).check is False
    assert build_parser().parse_args(["export", "--check"]).check is True


class FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def rollback(self):
        pass


def _cli(monkeypatch, tmp_path, clean=True):
    import hubnet.config as config_mod
    import hubnet.db as db

    root = _write_runs(tmp_path, (ROOT / "config" / "final_runs.yaml").read_text(encoding="utf-8"))
    (root / "config" / "base.yaml").write_bytes((ROOT / "config" / "base.yaml").read_bytes())
    seen = {}

    def fake_build(conn, r, final, solver=None, now=None):
        seen.update(root=r, final=final, solver=solver)
        return _export()
    monkeypatch.setattr(config_mod, "project_root", lambda start=None: root)
    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(ex, "git_state", lambda r: ("abc1234", clean))
    monkeypatch.setattr(ex, "build_export", fake_build)
    return root, seen


def test_cli_export_writes_and_check_passes(monkeypatch, tmp_path, capsys):
    root, seen = _cli(monkeypatch, tmp_path)
    assert main(["export"]) == 0
    out = capsys.readouterr().out
    assert "1 tables, 1 rows" in out and "Wrote outputs/tables/ and outputs/run_manifest.json" in out
    assert (root / "outputs" / "tables" / "model_demo.csv").is_file()
    assert seen["solver"] == {"name": "highs", "time_limit_s": 600, "gap_rel": 0.0001, "threads": 1, "seed": 42}
    assert [r.run_id for r in seen["final"]][-1] == 908
    assert main(["export", "--check"]) == 0
    assert "export check: 1 of 1 tables identical; outputs/ matches the database." in capsys.readouterr().out


def test_cli_check_reports_a_difference(monkeypatch, tmp_path, capsys):
    root, _ = _cli(monkeypatch, tmp_path)
    assert main(["export"]) == 0
    (root / "outputs" / "tables" / "model_demo.csv").write_bytes(b"k,v\na,9\n")
    capsys.readouterr()
    assert main(["export", "--check"]) == 1
    out = capsys.readouterr().out
    assert "DIFFERENT model_demo.csv: content differs" in out and "0 of 1 tables identical" in out


def test_cli_refuses_a_dirty_tree_but_check_does_not(monkeypatch, tmp_path, capsys):
    _cli(monkeypatch, tmp_path, clean=False)
    assert main(["export"]) == 1
    assert "uncommitted changes outside outputs/" in capsys.readouterr().out
    assert main(["export", "--check"]) == 1                    # runs; fails only because outputs/ is empty
    assert "run_manifest.json: missing" in capsys.readouterr().out


def test_cli_reports_a_refusal(monkeypatch, tmp_path, capsys):
    _cli(monkeypatch, tmp_path)

    def refuse(*a, **k):
        raise ex.ExportError("run 908 (kpis) is FAIL, not PASS")
    monkeypatch.setattr(ex, "build_export", refuse)
    assert main(["export"]) == 1
    assert "export refused (nothing written): run 908 (kpis) is FAIL, not PASS" in capsys.readouterr().out

