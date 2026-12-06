"""hubnet no-speedup (CN-83): the parser knows the command; a broken scenarios file stops before any database work;
stored rows are read back with NULL as None."""
import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from hubnet.__main__ import _read_rows, build_parser, main
from hubnet.config import project_root


def test_parser_has_no_speedup_command():
    assert build_parser().parse_args(["no-speedup"]).command == "no-speedup"


def test_broken_scenarios_file_is_refused(tmp_path, monkeypatch, capsys):
    root = project_root()
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    for name in ("parameters.yaml", "base.yaml", "scenarios.yaml", "sensitivity.yaml"):
        shutil.copy(root / "config" / name, tmp_path / "config" / name)
    path = tmp_path / "config" / "scenarios.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("adoption: 0.5", "adoption: 2"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["no-speedup"]) == 1
    assert "no-speedup could not start: S07_partial_adoption_50: adoption must be in (0, 1)" in capsys.readouterr().out


def test_read_rows_turns_null_into_none():
    from decimal import Decimal
    seen = {}

    def fake_read(sql, params):
        seen["params"] = params
        return pd.DataFrame({"cost": [Decimal("1.50"), None], "hubs": ["H_SP:S", None], "share": [0.5, np.nan]})
    rows = _read_rows(fake_read, "SELECT 1", 615)
    assert seen["params"] == {"run": 615}
    assert rows == [{"cost": 1.5, "hubs": "H_SP:S", "share": 0.5}, {"cost": None, "hubs": None, "share": None}]


def test_command_end_to_end_on_a_small_network(monkeypatch, capsys):
    """The whole command with the database replaced by the small network of test_network_inputs and real
    HiGHS solves: base rows come from the same code at the stored phi, so S00 / S01 must match to the cent,
    every row reaches the store, and slower transit never raises an on-time share."""
    import hubnet.db as db
    import hubnet.model_store as store
    import hubnet.params as params_mod
    from hubnet.config import load_base, load_scenarios, load_sensitivity
    from hubnet.network_inputs import INPUT_QUERIES, typed_values
    from hubnet.params import load_parameters
    from hubnet.scenarios import network_builder as scen_builder
    from hubnet.scenarios import run_scenarios
    from hubnet.sensitivity import network_builder as sweep_builder
    from hubnet.sensitivity import run_sweeps, snapshot_rows
    spec = importlib.util.spec_from_file_location("ni_fixtures", Path(__file__).with_name("test_network_inputs.py"))
    nit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nit)                               # the small network of test_network_inputs
    FIT117_FULL, RENT, RUN117, _frames = nit.FIT117_FULL, nit.RENT, nit.RUN117, nit._frames

    root = project_root()
    frames = {**_frames(), "transit_fit": pd.DataFrame([{**FIT117_FULL, "n_resid": 5}])}
    runs = {"fit-freight": 116, "fit-transit": 117, "forecast": 191}
    params, base = load_parameters(root), load_base(root)
    values = typed_values(params)
    specs = {k: v for k, v in load_scenarios(root, base, params).items()
             if k in ("S00_status_quo", "S01_base", "S08_service_target")}
    snap = snapshot_rows(params, {"hub.rent": RENT}, base, runs)
    base_scen = run_scenarios(specs, scen_builder(frames, values, RENT), base, snap)
    base_sw9 = run_sweeps([load_sensitivity(root, base, params)["SW9"]], sweep_builder(frames, values, RENT), base)
    stored, by_query = {}, {q: name for name, q in INPUT_QUERIES.items()}

    def fake_read(sql, params=None):
        if sql in by_query:
            return frames[by_query[sql]]
        if "scenario_summary" in sql:
            return pd.DataFrame(base_scen.summary)
        if "sensitivity_point" in sql:
            return pd.DataFrame(base_sw9.points)
        return pd.DataFrame(snap)[["param_key", "value"]]

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def commit(self):
            stored["committed"] = True

    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(db, "read_sql", fake_read)
    monkeypatch.setattr(store, "latest_pass_run", lambda conn, c: {**runs, "scenarios": 615}[c])
    monkeypatch.setattr(store, "latest_pass_sweep_run", lambda conn, s: 616)
    monkeypatch.setattr(params_mod, "resolve_pointer", lambda conn, p, which: RENT)

    def fake_save(conn, result, root, started_at=None):
        stored["result"], stored["started_at"] = result, started_at
        return 999
    monkeypatch.setattr(store, "save_no_speedup_run", fake_save)

    assert main(["no-speedup"]) == 0
    out = capsys.readouterr().out
    result = stored["result"]
    assert stored["committed"] and "model run 999 (PASS): all cases checked." in out
    assert stored["started_at"].tzinfo is not None                                   # step 19b: start of the work
    assert "Base runs: scenarios 615, sensitivity 616" in out and "SW9 frontier" in out
    assert [c["passed"] for c in result.checks] == [True] * 4                      # S00, S01 at both levels
    assert {(r["scenario_id"], r["volume_level"]) for r in result.scenarios.summary} == {
        (s, lv) for s in specs for lv in ("observed", "scaled")}
    snap_v = {r["param_key"]: r["value"] for r in result.snapshot}
    assert snap_v["transit.design_trend_phi"] == 0.0 and snap_v["base_run.scenarios"] == 615
    assert snap_v["transit.design_shift"] == RUN117["C(month)[T.2018-07]"]          # held at the July level
    base_rows = {(r["scenario_id"], r["volume_level"]): r for r in base_scen.summary}
    for r in result.scenarios.summary:
        if r["scenario_id"] == "S00_status_quo":
            b = base_rows[("S00_status_quo", r["volume_level"])]
            assert all(r[f"service_{d}"] <= b[f"service_{d}"] + 1e-12 for d in (5, 7, 10, 14, 21))
    assert result.sweep.points and {p["sweep_id"] for p in result.sweep.points} == {"SW9"}
