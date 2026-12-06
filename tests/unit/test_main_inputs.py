"""hubnet inputs: the parser knows the command; the summary prints gates, sources, costs and M0; the run stores
its parameter snapshot and the time its work began (Phase 11, step 19b)."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from hubnet.__main__ import build_parser, inputs_summary, main
from hubnet.network_inputs import derived_costs, typed_values
from hubnet.params import load_parameters

ROOT = Path(__file__).resolve().parents[2]


def _ni(checks):
    costs = derived_costs(typed_values(load_parameters(ROOT)), 20.36, 1.25)
    summary = {"commodities": 5675.0, "design_shipments": 74464.9, "design_billable_kg": 243032.48,
               "candidate_hubs": 18.0, "lanes": 378.0, "routes_kept": 9683.0, "routes_excluded_range": 0.0,
               "share_shipments_with_hub_option": 0.766, "m0_cost": 1878170.79, "observed_base_freight": 1656729.31,
               "m0_vs_observed": 1.1337, "fallback_commodities": 1.0, "handoff_imputed_commodities": 7.0,
               "unseen_region_direct_parcels": 17.0, "routes_unseen_region": 103.0,
               **{f"m0_service_{d}": p for d, p in ((5, .245), (7, .448), (10, .69), (14, .856), (21, .954))}}
    return SimpleNamespace(summary=summary, costs=costs, checks=checks,
                           settings={"volume": 1.0, "growth_case": "central", "d_values": (5, 7, 10, 14, 21)})


def test_parser_has_inputs_command():
    assert build_parser().parse_args(["inputs"]).command == "inputs"


def test_inputs_summary_lines():
    lines = inputs_summary(_ni({"a": True, "b": True}), {"fit-freight": 116, "fit-transit": 117, "forecast": 191})
    assert lines[0] == "Checks: 2 of 2 pass"
    assert "freight run 116, transit run 117, forecast run 191; volume x1, growth central" in lines[1]
    assert "design-year shipments 74,465, billable 243.0 t" in lines[2]
    assert "18 candidate hubs, 378 lanes, 9,683 routes (excluded by range 0)" in lines[3]
    assert "hub S R$ 1.61M/yr" in lines[4]
    assert "M0 (all direct, modeled) R$ 1,878,171/yr vs observed base-year freight R$ 1,656,729 (x1.134)" == lines[5]
    assert lines[6].endswith("21 d 95.4%")
    assert "routes from unseen-region hubs 103" in lines[7]


def test_inputs_summary_names_failing_checks():
    lines = inputs_summary(_ni({"a": True, "recon_base_shipments": False}), {"fit-freight": 1, "fit-transit": 2, "forecast": 3})
    assert lines[0] == "Checks: 1 of 2 pass; failing: recon_base_shipments"


def test_inputs_run_stores_its_snapshot_and_start_time(monkeypatch, capsys):
    import hubnet.db as db
    import hubnet.model_store as store
    import hubnet.network_inputs as ni_mod
    import hubnet.params as params_mod

    runs = {"fit-freight": 116, "fit-transit": 117, "forecast": 191}
    saved = {}

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def commit(self):
            saved["committed"] = True

    def fake_save(conn, rows, passed, note, root, snapshot=(), started_at=None):
        saved.update(rows=rows, passed=passed, snapshot=snapshot, started_at=started_at,
                     saved_at=datetime.now(timezone.utc))
        return 641

    ni = _ni({"a": True})
    ni.passed = True
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(db, "connect", lambda *a, **k: FakeConn())
    monkeypatch.setattr(store, "latest_pass_run", lambda conn, c: runs[c])
    monkeypatch.setattr(store, "save_network_inputs", fake_save)
    monkeypatch.setattr(params_mod, "resolve_pointer", lambda conn, p, which: 20.36)
    monkeypatch.setattr(ni_mod, "read_inputs", lambda read, fr, tr, fc: {"frames": (fr, tr, fc)})
    monkeypatch.setattr(ni_mod, "build_inputs", lambda frames, values, rent: ni)
    monkeypatch.setattr(ni_mod, "storage_rows", lambda n, r, rent: {"stub": rent})
    assert main(["inputs"]) == 0
    assert "model run 641 (PASS): all checks pass." in capsys.readouterr().out
    snap = {r["param_key"]: r for r in saved["snapshot"]}
    assert {k: snap[f"source_run.{k}"]["value"] for k in runs} == {k: float(v) for k, v in runs.items()}
    assert snap["hub.rent"]["is_pointer"] and snap["hub.rent"]["value"] == 20.36
    assert set(snap) >= set(load_parameters(ROOT))                    # every parameter in parameters.yaml
    assert saved["started_at"].tzinfo is not None and saved["started_at"] <= saved["saved_at"]
    assert saved["rows"] == {"stub": 20.36} and saved["committed"]
