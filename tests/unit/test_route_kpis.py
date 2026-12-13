"""CN-84 (Phase 11, step 19d): K29 mean purchase-to-delivery days and K30 tonne-km / average haul from stored
flows and rebuilt route options, with the recomputed K28 shares as the proof that the rebuild matches the solve."""
import numpy as np
import pandas as pd
import pytest

from hubnet import route_kpis as rk
from hubnet.network_inputs import STORED_D, TransitCoefs, expected_transit_days, prob_within


def _tc(resid=(-0.5, -0.2, 0.0, 0.3, 0.9), floor=0.25):
    return TransitCoefs(params={}, floor_km=5.0, min_transit_days=floor, design_shift=0.0,
                        resid=tuple(sorted(resid)), range_km={})


def test_expected_transit_by_brute_force():
    c = _tc()
    mu = np.array([-3.0, -1.6, -1.0, 0.0, 1.2, 2.5])
    want = [np.mean([max(np.exp(m + e), c.min_transit_days) for e in c.resid]) for m in mu]
    assert expected_transit_days(c, mu) == pytest.approx(want, rel=1e-12)


def test_expected_transit_floor_binds_and_tie_at_the_floor():
    c = _tc()
    assert expected_transit_days(c, [-20.0])[0] == pytest.approx(0.25)          # every draw below the floor
    mu = np.log(0.25) + 0.5                                                    # exp(mu - 0.5) = floor exactly
    want = np.mean([max(np.exp(mu + e), 0.25) for e in c.resid])
    assert expected_transit_days(c, [mu])[0] == pytest.approx(want, rel=1e-12)


def test_expected_transit_is_the_mean_of_the_distribution_prob_within_uses():
    """E[T] = floor + integral of (1 - P(T <= t)) dt above the floor, with P from prob_within."""
    c = _tc(resid=np.random.default_rng(7).normal(0, 0.4, 200))
    mu = 1.1
    t = np.linspace(c.min_transit_days, 60, 400_001)
    tail = 1 - prob_within(c, np.full(t.size, mu), t)
    integral = c.min_transit_days + np.sum((tail[1:] + tail[:-1]) / 2 * np.diff(t))
    assert expected_transit_days(c, [mu])[0] == pytest.approx(integral, rel=1e-4)


def test_expected_transit_rises_with_mu():
    days = expected_transit_days(_tc(), np.linspace(-4, 3, 50))
    assert (np.diff(days) >= 0).all()


def _tables():
    p = {f"p_{d}": v for d, v in zip(STORED_D, (0.1, 0.3, 0.6, 0.9, 1.0))}
    q = {f"p_{d}": v for d, v in zip(STORED_D, (0.0, 0.2, 0.5, 0.8, 1.0))}
    direct = pd.DataFrame([{"flow_id": "k1", **p, "lead_days": 8.0, "km": 400.0},
                           {"flow_id": "k2", **p, "lead_days": 12.0, "km": 2000.0}])
    hub = pd.DataFrame([{"flow_id": "k2", "hub_id": "H", **q, "lead_days": 10.0, "km": 1800.0}])
    return rk.RouteTables(direct, hub, pd.Series({"k1": 2.0, "k2": 5.0}), True)


FLOWS = [{"flow_id": "k1", "route": "direct", "hub_id": None, "shipments": 10.0},
         {"flow_id": "k2", "route": "direct", "hub_id": None, "shipments": 6.0},
         {"flow_id": "k2", "route": "H", "hub_id": "H", "shipments": 4.0}]


def test_case_kpis_by_hand():
    k = rk.case_kpis(FLOWS, _tables())
    assert k["shipments"] == 20.0
    assert k["actual_kg"] == 10 * 2 + 6 * 5 + 4 * 5                                   # 70 kg
    assert k["mean_lead_days"] == pytest.approx((10 * 8 + 6 * 12 + 4 * 10) / 20)     # 9.6 days
    kgkm = 20 * 400 + 30 * 2000 + 20 * 1800                                          # 104,000 kg-km
    assert k["tonne_km"] == pytest.approx(kgkm / 1000) and k["avg_haul_km"] == pytest.approx(kgkm / 70)
    assert k["service"][5] == pytest.approx((10 * 0.1 + 6 * 0.1 + 4 * 0.0) / 20)
    assert k["service"][10] == pytest.approx((10 * 0.6 + 6 * 0.6 + 4 * 0.5) / 20)


@pytest.mark.parametrize("flows, message", [
    ([], "no stored flows"),
    ([{"flow_id": "k1", "route": "G", "hub_id": "G", "shipments": 1.0}], "without a rebuilt route"),
    ([{"flow_id": "k9", "route": "direct", "hub_id": None, "shipments": 1.0}], "without a rebuilt route"),
])
def test_case_kpis_refuses_flows_it_cannot_join(flows, message):
    with pytest.raises(rk.RouteKpiError, match=message):
        rk.case_kpis(flows, _tables())


def _row(**kw):
    k = rk.case_kpis(FLOWS, _tables())
    return {"scenario_id": "S01_base", "volume_level": "scaled", "model": "M1", "status": "Optimal",
            "shipments": 20.0, **{f"service_{d}": k["service"][d] for d in STORED_D}, **kw}


def test_case_checks_pass_and_fail():
    k = rk.case_kpis(FLOWS, _tables())
    ok = rk.case_checks(615, _row(), k)
    assert [(c["case_id"], c["check_name"], c["passed"]) for c in ok] == [
        ("615:S01_base@scaled", "flows_add_up_to_stored_shipments", True),
        ("615:S01_base@scaled", "service_recomputed_equals_stored", True)]
    assert {c["case_kind"] for c in ok} == {"identity"}
    bad = rk.case_checks(615, _row(shipments=20.5, service_10=_row()["service_10"] + 1e-5), k)
    assert [c["passed"] for c in bad] == [False, False] and "largest gap 1.00e-05" in bad[1]["detail"]
    none = rk.case_checks(615, _row(**{f"service_{d}": None for d in STORED_D}), k)
    assert none[1]["passed"] is False                                    # nothing compared is not a pass


def test_run_route_kpis_skips_unsolved_cases_and_builds_each_route_set_once():
    built = []

    def tables_for(phi, overrides):
        built.append((phi, overrides))
        return _tables()

    summary = [_row(), _row(volume_level="observed"), _row(scenario_id="S05_slow", status="Optimal"),
               _row(scenario_id="S08_service_target", model="M2", status="Infeasible")]
    flows = {(r["scenario_id"], r["volume_level"]): FLOWS for r in summary}
    sources = [rk.Source(615, "scenarios", summary, flows), rk.Source(858, "no-speedup", summary[:1], flows, 0.0)]
    over = {"S05_slow": (("network.departures_per_week", 3.0),)}
    out = rk.run_route_kpis(sources, lambda sid: over.get(sid, ()), tables_for, [{"param_key": "x", "value": 1.0}])
    assert built == [(None, ()), (None, over["S05_slow"]), (0.0, ())]
    assert [(r["source_run_id"], r["scenario_id"], r["volume_level"]) for r in out.rows] == [
        (615, "S01_base", "scaled"), (615, "S01_base", "observed"), (615, "S05_slow", "scaled"),
        (858, "S01_base", "scaled")]
    assert out.passed and out.note == "all cases checked" and len(out.checks) == 8
    assert out.snapshot == [{"param_key": "x", "value": 1.0}]
    assert set(out.rows[0]) == {"source_run_id", "scenario_id", "volume_level", "shipments", "actual_kg",
                                "mean_lead_days", "tonne_km", "avg_haul_km"}


def test_failed_inputs_or_checks_fail_the_run():
    t = _tables()
    failing = rk.RouteTables(t.direct, t.hub, t.kg_per_shipment, False)
    out = rk.run_route_kpis([rk.Source(615, "scenarios", [_row()], {("S01_base", "scaled"): FLOWS})],
                            lambda sid: (), lambda phi, ov: failing, [])
    assert not out.passed and out.note.startswith("1 problem(s): inputs failed for phi None")
    out = rk.run_route_kpis([rk.Source(615, "scenarios", [_row(shipments=99.0)], {("S01_base", "scaled"): FLOWS})],
                            lambda sid: (), lambda phi, ov: t, [])
    assert not out.passed and "615:S01_base@scaled flows_add_up_to_stored_shipments" in out.note
    assert not rk.RouteKpiResult().passed and rk.RouteKpiResult().note == "no solved case"


def test_source_phi_and_like_for_like_snapshot():
    variant = [{"param_key": "network.rho", "value": 1.3}, {"param_key": "transit.design_trend_phi", "value": 0.0},
               {"param_key": "transit.design_shift", "value": -0.32}, {"param_key": "base_run.scenarios", "value": 615}]
    assert rk.source_phi("scenarios", variant) is None and rk.source_phi("no-speedup", variant) == 0.0
    with pytest.raises(rk.RouteKpiError, match="design_trend_phi"):
        rk.source_phi("no-speedup", variant[:1])
    current = [{"param_key": "network.rho", "value": 1.3}, {"param_key": "source_run.scenarios", "value": 615}]
    assert rk.snapshot_mismatches(variant, current) == []
    assert rk.snapshot_mismatches([{"param_key": "network.rho", "value": 1.4}], current) == ["network.rho"]
    assert rk.snapshot_mismatches([{"param_key": "hub.rent", "value": 20.0}], current) == ["hub.rent"]


def test_kpi_lines():
    out = rk.run_route_kpis([rk.Source(615, "scenarios", [_row()], {("S01_base", "scaled"): FLOWS})],
                            lambda sid: (), lambda phi, ov: _tables(), [])
    lines = rk.kpi_lines(out, [rk.Source(615, "scenarios", [_row()], {})])
    assert lines[0].startswith("run  scenario")
    assert lines[1].split() == ["615", "S01_base", "scaled", "M1", "9.600", "104", "1485.7"]
    assert lines[-1] == "Checks: 2 of 2 pass; 1 solved cases"

