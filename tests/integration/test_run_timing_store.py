"""Phase 11 step 19b on the TEST database: model.run.started_at records when a command's work began (not the
save time), and an inputs run stores its parameter snapshot. Every row is rolled back."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from hubnet import db
from hubnet import model_store as ms
from hubnet.config import project_root

REPO = project_root(Path(__file__).parent)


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


def test_started_at_is_the_time_the_work_began(conn):
    began = datetime.now(timezone.utc) - timedelta(minutes=21)
    run_id = ms.start_run(conn, "no-speedup", REPO, began)
    ms.finish_run(conn, run_id, "PASS")
    started, finished = conn.execute("SELECT started_at, finished_at FROM model.run WHERE run_id = %s",
                                     (run_id,)).fetchone()
    assert started == began and (finished - started) >= timedelta(minutes=21)
    default = ms.start_run(conn, "no-speedup", REPO)                       # no time given: the database default
    assert conn.execute("SELECT started_at > %s FROM model.run WHERE run_id = %s", (began, default)).fetchone()[0]
    with pytest.raises(ms.ModelStoreError, match="time zone"):
        ms.start_run(conn, "no-speedup", REPO, datetime(2026, 12, 5, 12, 0))


def _network_rows(conn) -> dict:
    fr, tr, fc = (ms.start_run(conn, c, REPO) for c in ("fit-freight", "fit-transit", "forecast"))
    p = {"p_5": 0.2, "p_7": 0.4, "p_10": 0.6, "p_14": 0.8, "p_21": 0.9}
    return {
        "network_input": [{"freight_run_id": fr, "transit_run_id": tr, "forecast_run_id": fc, "volume": 1.0,
                           "growth_case": "central", "threshold_share": 0.005, "l_max_km": 600.0, "rho": 1.3,
                           "rent_brl_m2_month": 20.36, "truck_payload_kg": 15000.0, "load_factor": 0.7,
                           "min_trips_per_year": 156.0, "handling_per_parcel": 0.3, "first_mile_per_parcel": 1.0,
                           "n_commodities": 1, "n_hubs": 1, "n_routes": 1, "n_routes_excluded": 0,
                           "design_shipments": 3.06, "design_billable_kg": 8.16, "m0_cost": 50.0,
                           "observed_base_freight": 45.0, "n_checks": 14, "failed_checks": None}],
        "network_hub": [{"hub_id": "H_SP", "size": "S", "city": "sao paulo", "state": "SP", "region_code": "SE",
                         "state_kg_share": 0.4, "area_m2": 5000.0, "fixed_cost": 1.6e6, "capacity_parcels": 3e6}],
        "network_lane": [{"origin_state": "SP", "hub_id": "H_SP", "gc_km": 10.0, "road_km": 12.3, "trip_cost": 253.0}],
        "network_commodity": [{"flow_id": "SP_010", "origin_state": "SP", "dest_cep3": "010", "dest_state": "SP",
                               "dest_region": "SE", "g": 1.02, "base_shipments": 3.0, "base_billable_kg": 8.0,
                               "base_actual_kg": 6.0, "base_freight_paid": 45.0, "n": 3.06, "w": 8.16,
                               "actual_kg": 6.12, "fallback": False, "handoff_imputed": False,
                               "unseen_region_parcels": 0.0}],
        "route_option": [{"flow_id": "SP_010", "route": "direct", "hub_id": None, "parcel_cost": 50.0, "km_oh": None,
                          "km_hd": None, "km_od": None, "tau_days": 0.0, **p, "in_range": True, "unseen_region": False}]}


def test_inputs_run_stores_its_parameter_snapshot(conn):
    snapshot = [{"param_key": "hub.rent", "value": 20.36, "low": None, "high": None, "unit": "BRL/m2/month",
                 "class": "EXT", "source": "ref.warehouse_rent", "is_pointer": True},
                {"param_key": "source_run.fit-freight", "value": 116.0, "low": None, "high": None, "unit": "run_id",
                 "class": "CFG", "source": "latest PASS run", "is_pointer": False}]
    run_id = ms.save_network_inputs(conn, _network_rows(conn), True, "all checks pass", REPO, snapshot=snapshot,
                                    started_at=datetime.now(timezone.utc) - timedelta(seconds=90))
    keys = [r[0] for r in conn.execute("SELECT param_key FROM model.param_snapshot WHERE run_id = %s ORDER BY 1",
                                       (run_id,)).fetchall()]
    assert keys == ["hub.rent", "source_run.fit-freight"]
    seconds = conn.execute("SELECT extract(epoch FROM finished_at - started_at) FROM model.run WHERE run_id = %s",
                           (run_id,)).fetchone()[0]
    assert float(seconds) >= 90
    bare = ms.save_network_inputs(conn, _network_rows(conn), True, "all checks pass", REPO)   # no snapshot given
    assert conn.execute("SELECT count(*) FROM model.param_snapshot WHERE run_id = %s", (bare,)).fetchone()[0] == 0
