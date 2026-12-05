"""Planted-defect tests for every data-quality check (Phase 10, step 18f; CN-81 part A).

Runs on the TEST database only (default olist_network_test, override with HUBNET_TEST_DATABASE;
the name must end in _test). It drops and rebuilds the project schemas there; olist_network is never
touched. Data: tests/integration/synth_olist.py (synthetic, no Olist rows).

Every one of the 95 rows of dq.v_check is proven to fire, in one of three ways:
  planted     a defect in the CSVs moves exactly its check (dirty vs clean build), at its severity
  constraint  a defect a stg constraint rejects: build-sql stops in the named file, nothing committed
  tampered    a reconciliation check (core vs stg, mart vs core, ref structure) after one row of a
              built table is changed inside a transaction that is rolled back
plus the raw-file checks R01-R03 of `hubnet load`, and `hubnet check` stopping on a FAIL.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from synth_olist import (
    CLEAN_NONZERO,
    CONSTRAINT_DEFECTS,
    FILES,
    PLANTED,
    clean_dataset,
    dirty_dataset,
    write_dataset,
    write_manifest,
)

from hubnet import db
from hubnet.compare import CompareError, compare, fingerprint
from hubnet.config import project_root
from hubnet.dq import DataQualityError, raw_check_rows, record_results, run_checks
from hubnet.ingest import RawLoadError, load_raw
from hubnet.sqlrun import build_all

TEST_DB_ENV = "HUBNET_TEST_DATABASE"
REPO = project_root(Path(__file__).parent)
SCHEMAS = ("raw", "stg", "ref", "core", "mart", "model", "dq", "bi")
DATASETS = {"clean": clean_dataset, "dirty": dirty_dataset}


class Pipeline:
    """load -> build-sql -> dq.v_check on synthetic data in the test database, remembering what it holds."""

    def __init__(self, dbname: str, root: Path) -> None:
        self.dbname, self.root = dbname, root
        self.state: str | None = None
        self.snapshots: dict[str, dict[tuple[str, str], tuple[str, int]]] = {}

    def connect(self) -> psycopg.Connection:
        conn = db.connect()
        actual = conn.execute("select current_database()").fetchone()[0]
        if actual != self.dbname:                     # never run destructive SQL anywhere else
            conn.close()
            raise RuntimeError(f"connected to {actual}, expected the test database {self.dbname}")
        return conn

    def drop_schemas(self) -> None:
        with self.connect() as conn:
            for schema in SCHEMAS:
                conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            conn.commit()
        self.state = "empty"

    def write(self, ds) -> None:
        write_dataset(ds, self.root, REPO)

    def ensure(self, name: str) -> dict[tuple[str, str], tuple[str, int]]:
        """Load and build dataset `name` unless the database already holds it; return its check snapshot."""
        if self.state != name:
            self.state = None
            self.write(DATASETS[name]())
            load_raw(self.root)
            build_all(self.root)
            self.state = name
            self.snapshots[name] = self.checks()
        return self.snapshots[name]

    def checks(self, conn: psycopg.Connection | None = None) -> dict[tuple[str, str], tuple[str, int]]:
        sql = "select check_id, object, severity, rows_failed from dq.v_check order by seq"
        if conn is not None:
            return {(c, o): (s, n) for c, o, s, n in conn.execute(sql).fetchall()}
        with self.connect() as own:
            return self.checks(own)

    def counts(self, *tables: str) -> dict[str, int]:
        with self.connect() as conn:
            return {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in tables}


@pytest.fixture(scope="module")
def test_db():
    name = os.environ.get(TEST_DB_ENV, "olist_network_test")
    if not name.endswith("_test"):
        pytest.fail(f"{TEST_DB_ENV}={name!r}: these tests drop schemas, so the name must end in _test")
    try:
        db.load_settings()                            # read .env first, so the override below wins
    except db.DatabaseConfigError as exc:
        pytest.skip(str(exc))
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("PGDATABASE", name)
        try:
            db.connect().close()
        except psycopg.OperationalError as exc:
            pytest.skip(f"test database {name} not available: {exc}")
        yield name


@pytest.fixture(scope="module")
def pipe(test_db, tmp_path_factory) -> Pipeline:
    pipeline = Pipeline(test_db, tmp_path_factory.mktemp("synth_root"))
    pipeline.drop_schemas()
    return pipeline


# ---------------------------------------------------------------- empty database, clean data ----

def test_load_build_and_logging_work_on_an_empty_database(pipe):
    pipe.drop_schemas()
    pipe.write(clean_dataset())
    results = load_raw(pipe.root)                     # creates the schemas itself (step 18f fix)
    assert {(r.check_id, r.passed) for r in results} == {("R01", True), ("R02", True), ("R03", True)}
    with pipe.connect() as conn:
        conn.execute("DROP SCHEMA dq CASCADE")        # `hubnet load` logs before build-sql ever ran
        conn.commit()
    run_id, logged = record_results("load", raw_check_rows(results), pipe.root)
    assert len(logged) == 27 and {r.status for r in logged} == {"PASS"}
    build_all(pipe.root)
    pipe.state = "clean"
    pipe.snapshots["clean"] = pipe.checks()


def test_clean_data_trips_nothing_but_the_calibrated_rows(pipe):
    snap = pipe.ensure("clean")
    assert len(snap) == 95
    assert {k: n for k, (_, n) in snap.items() if n != 0} == CLEAN_NONZERO


# ---------------------------------------------------------------- planted data defects ----

def test_each_planted_defect_moves_exactly_its_check(pipe):
    clean = pipe.ensure("clean")
    dirty = pipe.ensure("dirty")
    moved = {k: dirty[k][1] - clean[k][1] for k in clean if dirty[k][1] != clean[k][1]}
    assert moved == {k: delta for k, (_, delta) in PLANTED.items()}


@pytest.mark.parametrize("key", sorted(PLANTED), ids=lambda k: f"{k[0]}:{k[1]}")
def test_planted_defect_has_its_severity(pipe, key):
    dirty = pipe.ensure("dirty")
    assert dirty[key][0] == PLANTED[key][0]


def test_hubnet_check_logs_every_row_and_stops_on_the_planted_defects(pipe):
    pipe.ensure("dirty")
    with pytest.raises(DataQualityError) as info:
        run_checks(pipe.root)
    results = {(r.check_id, r.object): r for r in info.value.results}
    assert len(results) == 95
    # BLOCK rows must be 0 on any data, so every planted BLOCK defect fails. FLAG/INFO thresholds are the
    # real Olist counts (e.g. S04 'without_payment' = 1), so on fixtures their PASS/FAIL is not meaningful.
    planted_block = {k for k, (severity, _) in PLANTED.items() if severity == "BLOCK"}
    assert len(planted_block) == 3
    assert {k for k in planted_block if results[k].status != "FAIL"} == set()
    with pipe.connect() as conn:
        status = conn.execute("select status, n_checks from dq.run where run_id = %s",
                              (info.value.run_id,)).fetchone()
    assert status == ("FAIL", 95)


# ---------------------------------------------------------------- constraint defects ----

STG_TABLES = ("stg.customers", "stg.sellers", "stg.orders", "stg.products", "stg.order_items",
              "stg.order_payments", "stg.order_reviews", "core.fact_shipment")


@pytest.mark.parametrize("defect", CONSTRAINT_DEFECTS, ids=lambda d: f"{d.check_id}:{d.name}")
def test_constraint_defect_stops_build_sql_and_commits_nothing(pipe, defect):
    pipe.ensure("clean")
    before = pipe.counts(*STG_TABLES)
    ds = clean_dataset()
    defect.plant(ds)
    pipe.write(ds)
    pipe.state = None
    load_raw(pipe.root)                               # raw accepts anything: every raw column is text
    with pytest.raises(db.SqlFileError) as info:
        build_all(pipe.root)
    message = str(info.value)
    assert message.startswith(defect.sql_file) and defect.message in message
    assert pipe.counts(*STG_TABLES) == before         # the failed build rolled back completely


# ---------------------------------------------------------------- tampered reconciliations ----

def _one(table: str, where: str = "true", key: str = "1") -> str:
    """WHERE clause selecting exactly one row of `table` (the first by `key` among rows matching `where`)."""
    return f"ctid = (SELECT ctid FROM {table} WHERE {where} ORDER BY {key} LIMIT 1)"


def _copy(table: str, column: str, old: str, new: str) -> str:
    """Insert a copy of the row whose `column` = old, with `column` = new."""
    return (f"CREATE TEMP TABLE t ON COMMIT DROP AS SELECT * FROM {table} WHERE {column} = '{old}'; "
            f"UPDATE t SET {column} = '{new}'; INSERT INTO {table} SELECT * FROM t")


OC_STATE = _one("mart.origin_concentration", "level = 'state'")
OC_SELLER = _one("mart.origin_concentration", "level = 'seller'")
FLOW = "order_id = (SELECT min(order_id) FROM core.fact_shipment WHERE include_in_flows)"
DROP_FLOW_CHECK = (
    "DO $$ DECLARE c text; BEGIN "
    "SELECT conname INTO STRICT c FROM pg_constraint WHERE conrelid = 'core.fact_shipment'::regclass "
    "AND pg_get_constraintdef(oid) LIKE '%include_in_flows%'; "
    "EXECUTE format('ALTER TABLE core.fact_shipment DROP CONSTRAINT %I', c); END $$")

# (check_id, object) -> (severity, tampering SQL, change in rows_failed vs the clean build)
TAMPERED = {
    ("S02", "stg.order_reviews.reviews_unaccounted_by_dedupe"):
        ("BLOCK", "DELETE FROM stg.order_reviews WHERE order_id = 'O002'", 1),
    ("S12", "stg.category_translation.is_manual"):
        ("INFO", "DELETE FROM stg.category_translation WHERE category = 'pc_gamer'", -1),
    ("X01", "ref.state_region.row_count_vs_27"):
        ("BLOCK", "INSERT INTO ref.state_region (state, ibge_code, state_name, region_code, region_name) "
                  "VALUES ('ZZ', 99, 'Test', 'N', 'Norte')", 1),
    ("X01", "ref.state_region.used_states_unmapped"):
        ("BLOCK", "UPDATE core.dim_geo_zip SET state = 'ZZ' WHERE zip_prefix = '01001'", 1),
    ("X02", "ref.price_index.row_count_vs_36"):
        ("BLOCK", "INSERT INTO ref.price_index (month, ipca_index) VALUES ('2020-01-01', 5000)", 1),
    ("X02", "ref.v_price_basis.base_year_months_missing"):
        ("BLOCK", "DELETE FROM ref.price_index WHERE month = '2018-01-01'", 1),
    ("X03", "ref.linehaul_tariff.row_count_vs_30"):
        ("BLOCK", "DELETE FROM ref.linehaul_tariff WHERE km_from = 2901", 1),
    ("X03", "ref.linehaul_tariff.band_gaps"):
        ("BLOCK", "DELETE FROM ref.linehaul_tariff WHERE km_from = 1501", 1),
    ("X03", "ref.v_linehaul_tariff_base_year.bands_not_deflated"):
        ("BLOCK", "DELETE FROM ref.price_index WHERE month = '2018-06-01'", 30),
    ("X04", "ref.warehouse_rent.model_roles_vs_3"):
        ("BLOCK", "UPDATE ref.warehouse_rent SET model_role = NULL WHERE obs_id = 10", 1),
    ("X04", "ref.v_warehouse_rent_base_year.incomplete_quarters"):
        ("BLOCK", "UPDATE ref.warehouse_rent SET quarter_start = '2020-01-01' WHERE obs_id = 12", 1),
    ("C01", "core.fact_order.rows_vs_stg"): ("BLOCK", _copy("core.fact_order", "order_id", "O002", "T002"), 1),
    ("C01", "core.fact_order_item.rows_vs_stg"):
        ("BLOCK", "DELETE FROM core.fact_order_item WHERE order_id = 'O002'", 1),
    ("C01", "core.fact_order_item.price_cents_vs_stg"):
        ("BLOCK", "UPDATE core.fact_order_item SET price = price + 0.01 WHERE order_id = 'O002'", 1),
    ("C01", "core.fact_order_item.freight_cents_vs_stg"):
        ("BLOCK", "UPDATE core.fact_order_item SET freight_value = freight_value + 0.01 "
                  "WHERE order_id = 'O002'", 1),
    ("C01", "core.dim_product.rows_vs_stg"): ("BLOCK", _copy("core.dim_product", "product_id", "P01", "T01"), 1),
    ("C01", "core.dim_customer.rows_vs_stg"):
        ("BLOCK", _copy("core.dim_customer", "customer_id", "C002", "T002"), 1),
    ("C01", "core.dim_seller.rows_vs_stg"): ("BLOCK", _copy("core.dim_seller", "seller_id", "S01", "T01"), 1),
    ("C01", "core.fact_shipment.rows_vs_order_seller_pairs"):
        ("BLOCK", _copy("core.fact_shipment", "seller_id", "S02", "S01").replace(
            "WHERE seller_id = 'S02'", "WHERE order_id = 'O002'"), 1),
    ("C01", "core.fact_shipment.units_vs_items"):
        ("BLOCK", "UPDATE core.fact_shipment SET n_items = n_items + 1 WHERE order_id = 'O002'", 1),
    ("C01", "core.fact_shipment.freight_cents_vs_items"):
        ("BLOCK", "UPDATE core.fact_shipment SET freight_paid = freight_paid + 0.01 "
                  "WHERE order_id = 'O002'", 1),
    ("C01", "core.fact_shipment.flows_vs_base_year_delivered_minus_excluded"):
        ("BLOCK", f"UPDATE core.fact_shipment SET include_in_flows = false WHERE {FLOW}", 1),
    ("C01", "core.dim_geo_cep3.kg_grams_vs_flows"):
        ("BLOCK", "UPDATE core.dim_geo_cep3 SET base_year_kg = base_year_kg + 0.001 "
                  f"WHERE {_one('core.dim_geo_cep3')}", 1),
    ("C01", "core.origin_gateway.kg_grams_vs_flows"):
        ("BLOCK", "UPDATE core.origin_gateway SET base_year_kg = base_year_kg + 0.001 "
                  f"WHERE {_one('core.origin_gateway')}", 1),
    ("C04", "core.fact_shipment.zero_km_between_different_zips"):
        ("BLOCK", "UPDATE core.fact_shipment SET distance_km = 0 "
                  f"WHERE {_one('core.fact_shipment', 'origin_zip <> dest_zip', 'order_id')}", 1),
    ("C04", "core.dist_origin_hub.missing_pairs"):
        ("BLOCK", f"DELETE FROM core.dist_origin_hub WHERE {_one('core.dist_origin_hub')}", 1),
    ("C04", "core.dist_hub_cep3.missing_pairs"):
        ("BLOCK", f"DELETE FROM core.dist_hub_cep3 WHERE {_one('core.dist_hub_cep3')}", 1),
    ("C04", "core.dist_origin_cep3.missing_pairs"):
        ("BLOCK", f"DELETE FROM core.dist_origin_cep3 WHERE {_one('core.dist_origin_cep3')}", 1),
    ("S15", "core.fact_shipment.multi_seller_in_transit_fit_or_dispatch"):
        ("FLAG", "UPDATE core.fact_order SET is_multi_seller = true WHERE order_id = "
                 "(SELECT min(order_id) FROM core.fact_shipment WHERE include_in_transit_fit)", 1),
    # The table CHECK already forbids this; the dq row is a second guard, so the CHECK is dropped first.
    ("S16", "core.fact_shipment.flows_outside_base_year"):
        ("FLAG", f"{DROP_FLOW_CHECK}; UPDATE core.fact_shipment SET is_base_year = false WHERE {FLOW}", 1),
    ("S16", "core.fact_shipment.fits_outside_analysis_window"):
        ("FLAG", "UPDATE core.fact_shipment SET is_analysis_window = false WHERE order_id = "
                 "(SELECT min(order_id) FROM core.fact_shipment WHERE include_in_freight_fit)", 1),
    ("C02", "mart.demand_monthly_region.shipments_vs_core"):
        ("BLOCK", "UPDATE mart.demand_monthly_region SET shipments = shipments + 1 "
                  f"WHERE {_one('mart.demand_monthly_region')}", 1),
    ("C02", "mart.demand_monthly_region.freight_cents_vs_core"):
        ("BLOCK", "UPDATE mart.demand_monthly_region SET freight_paid = freight_paid + 0.01 "
                  f"WHERE {_one('mart.demand_monthly_region')}", 1),
    ("C02", "mart.demand_monthly_state.shipments_vs_region"):
        ("BLOCK", "UPDATE mart.demand_monthly_state SET shipments = shipments + 1 "
                  f"WHERE {_one('mart.demand_monthly_state')}", 1),
    ("C02", "mart.demand_monthly_region.grid_rows_missing"):
        ("BLOCK", "DELETE FROM mart.demand_monthly_region "
                  f"WHERE {_one('mart.demand_monthly_region', key='shipments, month_start, region_code')}", 1),
    ("C02", "mart.lane_state_base_year.shipments_vs_core"):
        ("BLOCK", "UPDATE mart.lane_state_base_year SET shipments = shipments + 1 "
                  f"WHERE {_one('mart.lane_state_base_year')}", 1),
    ("C02", "mart.lane_state_base_year.freight_cents_vs_core"):
        ("BLOCK", "UPDATE mart.lane_state_base_year SET freight_paid = freight_paid + 0.01 "
                  f"WHERE {_one('mart.lane_state_base_year')}", 1),
    ("C02", "mart.lane_state_base_year.cum_share_not_100"):
        ("BLOCK", "UPDATE mart.lane_state_base_year SET cum_spend_share_pct = cum_spend_share_pct - 0.01 "
                  f"WHERE {_one('mart.lane_state_base_year', key='cum_spend_share_pct DESC')}", 100),
    ("C02", "mart.service_monthly_region.delivered_vs_core"):
        ("BLOCK", "UPDATE mart.service_monthly_region SET delivered_orders = delivered_orders + 1 "
                  f"WHERE {_one('mart.service_monthly_region')}", 1),
    ("C02", "mart.seller_dispatch.measured_vs_core"):
        ("BLOCK", "UPDATE mart.seller_dispatch SET shipments_measured = shipments_measured + 1 "
                  f"WHERE {_one('mart.seller_dispatch')}", 1),
    ("C02", "mart.late_vs_review.orders_vs_core"):
        ("BLOCK", f"UPDATE mart.late_vs_review SET orders = orders + 1 WHERE {_one('mart.late_vs_review')}", 1),
    ("C02", "mart.origin_concentration.state_kg_grams_vs_flows"):
        ("BLOCK", "UPDATE mart.origin_concentration SET kg = kg + 0.001 "
                  f"WHERE {OC_STATE}", 1),
    ("C02", "mart.origin_concentration.seller_kg_grams_vs_flows"):
        ("BLOCK", "UPDATE mart.origin_concentration SET kg = kg + 0.001 "
                  f"WHERE {OC_SELLER}", 1),
    ("C02", "mart.freight_band.shipments_vs_core"):
        ("BLOCK", f"UPDATE mart.freight_band SET shipments = shipments + 1 WHERE {_one('mart.freight_band')}", 1),
    ("C03", "mart.od_flow_base_year.shipments_vs_flows"):
        ("BLOCK", "UPDATE mart.od_flow_base_year SET shipments = shipments + 1 "
                  f"WHERE {_one('mart.od_flow_base_year')}", 1),
    ("C03", "mart.od_flow_base_year.kg_grams_vs_flows"):
        ("BLOCK", "UPDATE mart.od_flow_base_year SET actual_kg = actual_kg + 0.001 "
                  f"WHERE {_one('mart.od_flow_base_year')}", 1),
    ("C03", "mart.od_flow_base_year.billable_kg_grams_vs_flows"):
        ("BLOCK", "UPDATE mart.od_flow_base_year SET billable_kg = billable_kg + 0.001 "
                  f"WHERE {_one('mart.od_flow_base_year')}", 1),
    ("C03", "mart.od_flow_base_year.commodities_vs_core_pairs"):
        ("BLOCK", f"DELETE FROM mart.od_flow_base_year WHERE {_one('mart.od_flow_base_year')}", 1),
    ("C03", "mart.shipment_model_frame.rows_vs_core_fit_shipments"):
        ("BLOCK", f"DELETE FROM mart.shipment_model_frame WHERE {_one('mart.shipment_model_frame')}", 1),
}


@pytest.mark.parametrize("key", list(TAMPERED), ids=lambda k: f"{k[0]}:{k[1]}")
def test_tampered_table_trips_its_reconciliation_check(pipe, key):
    clean = pipe.ensure("clean")
    severity, sql, change = TAMPERED[key]
    with pipe.connect() as conn:
        conn.execute(sql)
        after = pipe.checks(conn)
        conn.rollback()                               # the clean build is left exactly as it was
    assert after[key] == (severity, clean[key][1] + change)
    assert pipe.checks() == clean


# ---------------------------------------------------------------- coverage ----

def test_every_check_row_has_a_planted_constraint_or_tampered_defect(pipe):
    rows = set(pipe.ensure("clean"))
    planted, tampered = set(PLANTED), set(TAMPERED)
    constraint = {(d.check_id, d.object) for d in CONSTRAINT_DEFECTS}
    assert not (planted & tampered) and not (planted & constraint) and not (tampered & constraint)
    assert planted | tampered | constraint == rows


# ---------------------------------------------------------------- hubnet compare (step 18g) ----

def test_compare_finds_a_database_identical_to_itself(pipe):
    pipe.ensure("clean")
    diffs = compare(pipe.dbname, pipe.dbname, {})
    assert len(diffs) > 40 and all(d.same for d in diffs)
    with pytest.raises(CompareError, match="left database has no model run 999999"):
        compare(pipe.dbname, pipe.dbname, {999999: 1})


def test_fingerprint_moves_with_one_changed_value_and_ignores_run_ids(pipe):
    pipe.ensure("clean")
    with pipe.connect() as conn:
        before = fingerprint(conn, "core", "fact_order")
        conn.execute("UPDATE core.fact_order SET n_items = n_items + 1 WHERE order_id = 'O002'")
        assert fingerprint(conn, "core", "fact_order") != before
        a, b = (conn.execute("INSERT INTO model.run (command, hubnet_version, status) "
                             "VALUES ('inputs', %s, 'PASS') RETURNING run_id", (v,)).fetchone()[0]
                for v in ("x", "y"))
        fa = fingerprint(conn, "model", "run", {a: "inputs#1"})
        fb = fingerprint(conn, "model", "run", {b: "inputs#1"})
        assert (fa.rows, fa.digest) == (fb.rows, fb.digest) == (1, fa.digest)   # version is excluded
        for run, source in ((a, 116), (b, 3)):
            conn.execute("INSERT INTO model.param_snapshot (run_id, param_key, value, unit, class, source, is_pointer) "
                         "VALUES (%s, 'source_run.fit-freight', %s, 'run_id', 'CFG', 'latest PASS run', false)",
                         (run, source))
        pa = fingerprint(conn, "model", "param_snapshot", {a: "inputs#1", 116: "fit-freight#1"})
        pb = fingerprint(conn, "model", "param_snapshot", {b: "inputs#1", 3: "fit-freight#1"})
        assert (pa.rows, pa.digest) == (pb.rows, pb.digest)
        assert fingerprint(conn, "model", "param_snapshot", {b: "inputs#1"}).digest != pa.digest
        conn.rollback()
    with pipe.connect() as conn:
        assert fingerprint(conn, "core", "fact_order") == before


# ---------------------------------------------------------------- raw-file checks R01-R03 ----

def _failed(exc: RawLoadError) -> list[tuple[str, str]]:
    return [(r.check_id, r.table) for r in exc.results if not r.passed]


def test_r03_rejects_a_changed_or_missing_file_before_touching_the_database(pipe):
    pipe.ensure("clean")
    before = pipe.counts("raw.olist_customers", "raw.olist_sellers")
    pipe.write(clean_dataset())
    path = pipe.root / "data" / "raw" / FILES["olist_customers"]
    path.write_bytes(path.read_bytes() + b"C999,UC999,01001,sao paulo,SP\n")
    with pytest.raises(RawLoadError) as info:
        load_raw(pipe.root)
    assert _failed(info.value) == [("R03", "olist_customers")]
    path.unlink()
    with pytest.raises(RawLoadError) as info:
        load_raw(pipe.root)
    assert _failed(info.value) == [("R03", "olist_customers")]
    assert "missing file" in next(r.detail for r in info.value.results if not r.passed)
    assert pipe.counts("raw.olist_customers", "raw.olist_sellers") == before


def test_r02_rejects_a_renamed_column_and_rolls_back(pipe):
    pipe.ensure("clean")
    before = pipe.counts("raw.olist_orders", "raw.olist_customers")
    ds = clean_dataset()
    pipe.write(ds)
    path = pipe.root / "data" / "raw" / FILES["olist_orders"]
    path.write_bytes(path.read_bytes().replace(b"order_status", b"status", 1))
    write_manifest(pipe.root, {t: len(rows) for t, rows in ds.tables.items()})
    with pytest.raises(RawLoadError) as info:
        load_raw(pipe.root)
    assert _failed(info.value) == [("R02", "olist_orders")]
    assert pipe.counts("raw.olist_orders", "raw.olist_customers") == before


def test_r01_rejects_a_row_count_that_differs_from_the_manifest_and_rolls_back(pipe):
    pipe.ensure("clean")
    before = pipe.counts("raw.olist_sellers")
    ds = clean_dataset()
    pipe.write(ds)
    rows = {t: len(r) for t, r in ds.tables.items()}
    rows["olist_sellers"] += 1
    write_manifest(pipe.root, rows)
    with pytest.raises(RawLoadError) as info:
        load_raw(pipe.root)
    assert _failed(info.value) == [("R01", "olist_sellers")]
    assert pipe.counts("raw.olist_sellers") == before
