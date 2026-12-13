"""hubnet export on the TEST database (Phase 11, step 19f): two exports of the same runs are byte-identical,
only the frozen runs' rows are exported, model_run.csv holds no timestamps, and the export is refused for a
run that is not PASS or a row that points at a run outside the list. Every row is rolled back."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from hubnet import db
from hubnet import export as ex
from hubnet.config import project_root
from hubnet.model_store import finish_run, start_run

REPO = project_root(Path(__file__).parent)
SOLVED = {"total_cost": 100.0, "direct_cost": 60.0, "last_leg_cost": 20.0, "first_mile_handling_cost": 5.0,
          "linehaul_cost": 10.0, "fixed_cost": 5.0, "shipments": 10.0, "billable_kg": 50.0, "cost_per_shipment": 10.0,
          "cost_per_kg": 2.0, "n_hubs_s": 1, "n_hubs_l": 0, "hub_vector": "H_SP:S", "hub_share_shipments": 0.5,
          "hub_share_kg": 0.5, "checks_passed": True}
MART = ("export_demo",)


@pytest.fixture(scope="module")
def ddl(test_db):
    with db.connect() as conn:
        assert conn.execute("select current_database()").fetchone()[0] == test_db
        db.execute_file(conn, REPO / "sql" / "00_schemas.sql")
        db.execute_file(conn, REPO / "sql" / "70_model" / "70_model_tables.sql")
        conn.commit()
    return test_db


@pytest.fixture
def conn(ddl):
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


def _run(conn, command: str, status: str = "PASS") -> int:
    run_id = start_run(conn, command, REPO)
    finish_run(conn, run_id, status, "test")
    return run_id


def _summary(conn, run_id: int, scenario: str, status: str = "Optimal") -> None:
    row = {"run_id": run_id, "scenario_id": scenario, "volume_level": "scaled", "volume": 100.0, "model": "M1",
           "value_class": "Modeled", "status": status, **(SOLVED if status == "Optimal" else {})}
    conn.execute(f"INSERT INTO model.scenario_summary ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
                 list(row.values()))


def _kpi(conn, run_id: int, source: int, scenario: str) -> None:
    conn.execute("INSERT INTO model.scenario_kpi (run_id, source_run_id, scenario_id, volume_level, shipments, "
                 "actual_kg, mean_lead_days, tonne_km, avg_haul_km) VALUES (%s, %s, %s, 'scaled', 10, 40, 9.6, "
                 "104.0, 1485.7)", (run_id, source, scenario))


def _setup(conn, tmp_path: Path) -> tuple[Path, dict[str, int], int]:
    """One PASS run per command, with a few rows; one extra scenarios run that is not frozen."""
    runs = {c: _run(conn, c) for c in ex.COMMANDS}
    other = _run(conn, "scenarios")
    for sid in ("S01_base", "S02_demand_low", "S00_status_quo"):
        _summary(conn, runs["scenarios"], sid)
    _summary(conn, runs["scenarios"], "S06_busiest_hub_down", "NotSolved")
    _summary(conn, other, "S01_base")
    _kpi(conn, runs["kpis"], runs["scenarios"], "S01_base")
    _kpi(conn, runs["kpis"], runs["scenarios"], "S00_status_quo")
    conn.execute("INSERT INTO model.param_snapshot (run_id, param_key, value, unit, class, source, is_pointer) "
                 "VALUES (%s, 'source_run.fit-freight', %s, 'run_id', 'CFG', 'latest PASS run', false), "
                 "(%s, 'hub.rent', 20.36, 'BRL/m2/month', 'EXT', 'ref.warehouse_rent', true)",
                 (runs["scenarios"], float(runs["fit-freight"]), runs["scenarios"]))
    conn.execute("CREATE TABLE mart.export_demo (k text PRIMARY KEY, v numeric(8,4), d date, f boolean)")
    conn.execute("INSERT INTO mart.export_demo VALUES ('b', 2.5, '2018-09-01', true), ('a', NULL, NULL, false), "
                 "('S\u00e3o', 1, '2018-01-01', NULL)")
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "config" / "final_runs.yaml").write_text(
        "runs:\n" + "".join(f"  - {{run_id: {r}, command: {c}, role: test {c}}}\n" for c, r in runs.items()),
        encoding="utf-8")
    return root, runs, other


def test_two_exports_are_byte_identical_and_hold_only_frozen_runs(conn, tmp_path):
    root, runs, other = _setup(conn, tmp_path)
    final = ex.load_final_runs(root)
    first = ex.build_export(conn, root, final, marts=MART, now=datetime(2026, 12, 12, tzinfo=timezone.utc))
    second = ex.build_export(conn, root, final, marts=MART, now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert first.files == second.files
    assert {k: v for k, v in first.manifest.items() if k != "export"} == \
        {k: v for k, v in second.manifest.items() if k != "export"}
    out = tmp_path / "out"
    ex.write_export(first, out)
    assert ex.compare_export(second, out) == []

    files = first.files
    assert "model_run.csv" in files and "mart_export_demo.csv" in files and "model_scenario_kpi.csv" in files
    assert "model_final_run.csv" not in files                 # the frozen list is config, committed as YAML
    run_csv = files["model_run.csv"].decode()
    assert run_csv.splitlines()[0] == "run_id,command,git_commit,hubnet_version,status,note"
    assert len(run_csv.splitlines()) == 1 + len(ex.COMMANDS) and f"\n{other}," not in run_csv
    summary = files["model_scenario_summary.csv"].decode().splitlines()
    assert [line.split(",")[1] for line in summary[1:]] == [
        "S00_status_quo", "S01_base", "S02_demand_low", "S06_busiest_hub_down"]      # PK order, other run left out
    assert files["mart_export_demo.csv"] == (                       # code-point order: 'S' < 'a' < 'b'
        "k,v,d,f\nS\u00e3o,1.0000,2018-01-01,\na,,,false\nb,2.5000,2018-09-01,true\n".encode())
    m = first.manifest
    assert [r["run_id"] for r in m["runs"]] == sorted(runs.values())
    assert all(r["status"] == "PASS" and r["duration_s"] is not None for r in m["runs"])
    assert m["status_counts"]["model.scenario_summary"] == {str(runs["scenarios"]): {"NotSolved": 1, "Optimal": 3}}
    assert {t["file"]: t["rows"] for t in m["tables"]}["model_scenario_kpi.csv"] == 2
    assert m["config_sha256"] == ex.config_hashes(root)
    assert json.loads((out / "run_manifest.json").read_text())["export"]["exported_at"] == "2026-12-12T00:00:00+00:00"


def test_export_refuses_a_run_that_is_not_pass(conn, tmp_path):
    root, runs, _ = _setup(conn, tmp_path)
    conn.execute("UPDATE model.run SET status = 'FAIL' WHERE run_id = %s", (runs["kpis"],))
    with pytest.raises(ex.ExportError, match=rf"run {runs['kpis']} \(kpis\) is FAIL, not PASS"):
        ex.build_export(conn, root, ex.load_final_runs(root), marts=MART)


def test_export_refuses_rows_that_point_outside_the_frozen_runs(conn, tmp_path):
    root, runs, other = _setup(conn, tmp_path)
    _kpi(conn, runs["kpis"], other, "S01_base")
    with pytest.raises(ex.ExportError, match=rf"run {other} \(model.scenario_kpi.source_run_id\)"):
        ex.build_export(conn, root, ex.load_final_runs(root), marts=MART)


def test_export_refuses_a_missing_mart(conn, tmp_path):
    root, _, _ = _setup(conn, tmp_path)
    with pytest.raises(ex.ExportError, match="mart table\\(s\\) not built: no_such_mart"):
        ex.build_export(conn, root, ex.load_final_runs(root), marts=("no_such_mart",))
