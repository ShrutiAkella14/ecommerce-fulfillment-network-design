"""`hubnet kpis` (CN-84, Phase 11 step 19d): the command on the small network of test_network_inputs with real
HiGHS solves standing in for the stored scenarios (phi as stored) and no-speedup (phi 0) runs."""
import importlib.util
from pathlib import Path

import pandas as pd

from hubnet.__main__ import build_parser, main
from hubnet.config import project_root


def test_parser_has_kpis_command():
    assert build_parser().parse_args(["kpis"]).command == "kpis"


def _small_network():
    spec = importlib.util.spec_from_file_location("ni_fixtures", Path(__file__).with_name("test_network_inputs.py"))
    nit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nit)
    return nit


def _stored_runs():
    """Solve S00, S01 and S08 at both levels twice (stored phi; phi 0) as the two source runs would have."""
    from hubnet import no_speedup as ns
    from hubnet.config import load_base, load_scenarios
    from hubnet.network_inputs import design_shift_at, typed_values
    from hubnet.params import load_parameters
    from hubnet.scenarios import network_builder, run_scenarios
    from hubnet.sensitivity import snapshot_rows

    nit = _small_network()
    root = project_root()
    frames = {**nit._frames(), "transit_fit": pd.DataFrame([{**nit.FIT117_FULL, "n_resid": 5}])}
    runs = {"fit-freight": 116, "fit-transit": 117, "forecast": 191}
    params, base = load_parameters(root), load_base(root)
    values = typed_values(params)
    specs = {k: v for k, v in load_scenarios(root, base, params).items()
             if k in ("S00_status_quo", "S01_base", "S08_service_target")}
    snap = snapshot_rows(params, {"hub.rent": nit.RENT}, base, runs)
    scen = run_scenarios(specs, network_builder(frames, values, nit.RENT), base, snap)
    var = run_scenarios(specs, network_builder(frames, values, nit.RENT, transit_phi=0.0), base, snap)
    shifts = (nit.FIT117_FULL["design_shift"], design_shift_at(nit.FIT117_FULL, nit.RUN117, 0.0))
    var_snap = ns.variant_snapshot(snap, *shifts, {"scenarios": 615, "sensitivity": 616})
    return frames, runs, nit.RENT, {615: (scen, snap), 858: (var, var_snap)}


def test_command_end_to_end_on_a_small_network(monkeypatch, capsys):
    import hubnet.db as db
    import hubnet.model_store as store
    import hubnet.params as params_mod
    from hubnet.network_inputs import INPUT_QUERIES

    frames, runs, rent, stored_runs = _stored_runs()
    by_query, stored = {q: name for name, q in INPUT_QUERIES.items()}, {}

    def fake_read(sql, params=None):
        if sql in by_query:
            return frames[by_query[sql]]
        result, snap = stored_runs[params["run"]]
        if "scenario_summary" in sql:
            return pd.DataFrame(result.summary)
        if "scenario_flow" in sql:
            return pd.DataFrame(result.flows)[["scenario_id", "volume_level", "flow_id", "route", "hub_id", "shipments"]]
        return pd.DataFrame(snap)[["param_key", "value"]]

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def commit(self):
            stored["committed"] = True

    def fake_save(conn, result, root, started_at=None):
        stored["result"], stored["started_at"] = result, started_at
        return 999

    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(db, "read_sql", fake_read)
    monkeypatch.setattr(store, "latest_pass_run", lambda conn, c: {**runs, "scenarios": 615, "no-speedup": 858}[c])
    monkeypatch.setattr(params_mod, "resolve_pointer", lambda conn, p, which: rent)
    monkeypatch.setattr(store, "save_kpi_run", fake_save)

    assert main(["kpis"]) == 0
    out = capsys.readouterr().out
    result = stored["result"]
    assert stored["committed"] and stored["started_at"].tzinfo is not None
    assert "model run 999 (PASS): all cases checked." in out
    solved = {(run, r["scenario_id"], r["volume_level"]) for run, (res, _) in stored_runs.items()
              for r in res.summary if r["status"] in ("Optimal", "Feasible")}
    assert {(r["source_run_id"], r["scenario_id"], r["volume_level"]) for r in result.rows} == solved
    assert len(result.checks) == 2 * len(solved) and all(c["passed"] for c in result.checks)
    snap = {r["param_key"]: r["value"] for r in result.snapshot}
    assert snap["source_run.scenarios"] == 615 and snap["source_run.no-speedup"] == 858
    kpi = {(r["source_run_id"], r["scenario_id"], r["volume_level"]): r for r in result.rows}
    for level in ("observed", "scaled"):
        fast, slow = kpi[(615, "S00_status_quo", level)], kpi[(858, "S00_status_quo", level)]
        assert slow["mean_lead_days"] > fast["mean_lead_days"]        # no speed-up: slower, same routes and km
        assert slow["tonne_km"] == fast["tonne_km"] and slow["avg_haul_km"] == fast["avg_haul_km"]


def test_other_settings_in_a_source_run_stop_the_command(monkeypatch, capsys):
    import hubnet.db as db
    import hubnet.model_store as store
    import hubnet.params as params_mod

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(db, "read_sql", lambda sql, params=None: pd.DataFrame(
        [{"param_key": "network.rho", "value": 9.9}]))
    monkeypatch.setattr(store, "latest_pass_run", lambda conn, c: 1)
    monkeypatch.setattr(params_mod, "resolve_pointer", lambda conn, p, which: 20.36)
    assert main(["kpis"]) == 1
    assert "kpis could not start: scenarios run 1 was made with other settings (network.rho)" in capsys.readouterr().out


def test_missing_source_run_stops_the_command(monkeypatch, capsys):
    import hubnet.db as db
    import hubnet.model_store as store

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(store, "latest_pass_run", lambda conn, c: None if c == "no-speedup" else 1)
    assert main(["kpis"]) == 1
    assert "kpis could not start: no PASS run of no-speedup; run those commands first" in capsys.readouterr().out
