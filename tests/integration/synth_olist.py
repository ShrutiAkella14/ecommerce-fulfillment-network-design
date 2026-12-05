"""Synthetic Olist-shaped fixture data for the data-quality tests (Phase 10, step 18f; CN-81 part A).

Nothing here comes from the Olist files: every id, zip prefix, coordinate, price and date is invented.
The real CSVs are licensed CC BY-NC-SA and are never committed; these fixtures can be.

clean_dataset()  a small, internally consistent dataset: 7 states, 48 orders, every generic check = 0.
dirty_dataset()  the clean dataset plus PLANTED defects, each on its own new rows, so each one moves
                 exactly the check it targets (PLANTED maps check row -> change in rows_failed).
CONSTRAINT_DEFECTS  defects that stg constraints must reject: build-sql has to stop in the named file.

write_dataset() writes the 9 CSVs and a matching config/raw_files.yaml into a temporary project root,
so hubnet.ingest.load_raw(root) and hubnet.sqlrun.build_all(root) run unchanged on the fixtures.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import yaml

# Same order and spelling as sql/10_raw/10_raw_tables.sql (R02 compares the header with the table).
COLUMNS = {
    "olist_customers": ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city",
                        "customer_state"],
    "olist_geolocation": ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city",
                          "geolocation_state"],
    "olist_orders": ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
                     "order_delivered_carrier_date", "order_delivered_customer_date",
                     "order_estimated_delivery_date"],
    "olist_order_items": ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price",
                          "freight_value"],
    "olist_order_payments": ["order_id", "payment_sequential", "payment_type", "payment_installments",
                             "payment_value"],
    "olist_order_reviews": ["review_id", "order_id", "review_score", "review_comment_title",
                            "review_comment_message", "review_creation_date", "review_answer_timestamp"],
    "olist_products": ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
                       "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm",
                       "product_width_cm"],
    "olist_sellers": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
    "product_category_name_translation": ["product_category_name", "product_category_name_english"],
}
FILES = {
    "olist_customers": "olist_customers_dataset.csv",
    "olist_geolocation": "olist_geolocation_dataset.csv",
    "olist_orders": "olist_orders_dataset.csv",
    "olist_order_items": "olist_order_items_dataset.csv",
    "olist_order_payments": "olist_order_payments_dataset.csv",
    "olist_order_reviews": "olist_order_reviews_dataset.csv",
    "olist_products": "olist_products_dataset.csv",
    "olist_sellers": "olist_sellers_dataset.csv",
    "product_category_name_translation": "product_category_name_translation.csv",
}

# zip prefix -> (state, city label, lat, lng). Invented prefixes; coordinates near real capitals so the
# geography (distances, hub candidates) is plausible. Every point is inside the G3 Brazil box.
ZIPS = {
    "01001": ("SP", "sao paulo", -23.5500, -46.6300),
    "01002": ("SP", "sao paulo", -23.5600, -46.6400),
    "13001": ("SP", "campinas", -22.9000, -47.0600),
    "20001": ("RJ", "rio de janeiro", -22.9100, -43.1700),
    "30001": ("MG", "belo horizonte", -19.9200, -43.9400),
    "40001": ("BA", "salvador", -12.9700, -38.5000),
    "50001": ("PE", "recife", -8.0500, -34.8800),
    "80001": ("PR", "curitiba", -25.4300, -49.2700),
    "90001": ("RS", "porto alegre", -30.0300, -51.2300),
}
CUSTOMER_ZIPS = ["01001", "01002", "13001", "20001", "30001", "40001", "50001", "80001", "90001"]
SELLERS = [("S01", "01001"), ("S02", "13001"), ("S03", "20001"), ("S04", "30001"), ("S05", "80001"),
           ("S06", "90001")]
# product id, category, weight g, length, height, width cm
PRODUCTS = [
    ("P01", "beleza_saude", 300, 20, 10, 15),
    ("P02", "beleza_saude", 450, 25, 10, 20),
    ("P03", "informatica_acessorios", 800, 30, 8, 25),
    ("P04", "informatica_acessorios", 1200, 35, 10, 30),
    ("P05", "moveis_decoracao", 5000, 60, 40, 40),
    ("P06", "moveis_decoracao", 2500, 40, 30, 30),
    ("P07", "esporte_lazer", 900, 30, 20, 20),
    ("P08", "esporte_lazer", 1500, 50, 20, 20),
]
CATEGORIES = [("beleza_saude", "health_beauty"), ("informatica_acessorios", "computers_accessories"),
              ("moveis_decoracao", "furniture_decor"), ("esporte_lazer", "sports_leisure"),
              ("utilidades_domesticas", "housewares")]
N_ORDERS = 48
FIRST_MONTH = datetime(2017, 1, 1)     # orders spread over the 19-month analysis window Jan 2017 - Jul 2018
JULY_2018_DELIVERED = 3                # clean orders purchased in the last analysis month (S17 reference)


def ts(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def money(value: float) -> str:
    return f"{value:.2f}"


@dataclass
class Dataset:
    """The 9 raw tables as lists of rows (dicts keyed by source column name)."""

    tables: dict[str, list[dict[str, str]]] = field(default_factory=lambda: {t: [] for t in COLUMNS})

    def add(self, table: str, **row: str) -> None:
        missing = set(COLUMNS[table]) - set(row)
        extra = set(row) - set(COLUMNS[table])
        if missing or extra:
            raise ValueError(f"{table}: missing {sorted(missing)}, unexpected {sorted(extra)}")
        self.tables[table].append({c: row[c] for c in COLUMNS[table]})

    def rows(self, table: str) -> list[dict[str, str]]:
        return self.tables[table]

    def copy(self) -> Dataset:
        return Dataset(copy.deepcopy(self.tables))

    # ---- building blocks used by the clean data and by the planted defects ----

    def add_geo(self, zip_prefix: str, state: str, city: str, lat: float, lng: float) -> None:
        self.add("olist_geolocation", geolocation_zip_code_prefix=zip_prefix, geolocation_lat=f"{lat:.6f}",
                 geolocation_lng=f"{lng:.6f}", geolocation_city=city, geolocation_state=state)

    def add_customer(self, customer_id: str, zip_prefix: str, state: str, city: str) -> None:
        self.add("olist_customers", customer_id=customer_id, customer_unique_id="U" + customer_id,
                 customer_zip_code_prefix=zip_prefix, customer_city=city, customer_state=state)

    def add_order(self, order_id: str, customer_id: str, purchase: datetime, *, status: str = "delivered",
                  approved: datetime | None | str = "auto", carrier: datetime | None | str = "auto",
                  delivered: datetime | None | str = "auto", estimated: str | None = None,
                  items: list[tuple[str, str, float, float]] | None = None,
                  limits: list[datetime] | None = None, payment: float | None | str = "auto",
                  review_id: str | None = None) -> None:
        """One order with its items (product, seller, price, freight), payment and optional review."""
        approved = purchase + timedelta(hours=1) if approved == "auto" else approved
        carrier = purchase + timedelta(days=2) if carrier == "auto" else carrier
        delivered = purchase + timedelta(days=6) if delivered == "auto" else delivered
        estimated = estimated or ts(datetime.combine((purchase + timedelta(days=15)).date(), datetime.min.time()))
        self.add("olist_orders", order_id=order_id, customer_id=customer_id, order_status=status,
                 order_purchase_timestamp=ts(purchase),
                 order_approved_at=ts(approved) if approved else "",
                 order_delivered_carrier_date=ts(carrier) if carrier else "",
                 order_delivered_customer_date=ts(delivered) if delivered else "",
                 order_estimated_delivery_date=estimated)
        items = items or []
        for n, (product, seller, price, freight) in enumerate(items, start=1):
            limit = limits[n - 1] if limits else purchase + timedelta(days=5)
            self.add("olist_order_items", order_id=order_id, order_item_id=str(n), product_id=product,
                     seller_id=seller, shipping_limit_date=ts(limit), price=money(price),
                     freight_value=money(freight))
        if payment == "auto":
            payment = sum(p + f for _, _, p, f in items)
        if payment is not None:
            self.add("olist_order_payments", order_id=order_id, payment_sequential="1",
                     payment_type="credit_card", payment_installments="1", payment_value=money(payment))
        if review_id:
            created = (delivered or purchase) + timedelta(days=1)
            self.add_review(review_id, order_id, created, created + timedelta(days=1))

    def add_review(self, review_id: str, order_id: str, created: datetime, answered: datetime) -> None:
        self.add("olist_order_reviews", review_id=review_id, order_id=order_id, review_score="5",
                 review_comment_title="", review_comment_message="",
                 review_creation_date=ts(datetime.combine(created.date(), datetime.min.time())),
                 review_answer_timestamp=ts(answered))

    def add_product(self, product_id: str, category: str, weight: str, length: str, height: str,
                    width: str) -> None:
        self.add("olist_products", product_id=product_id, product_category_name=category,
                 product_name_lenght="40", product_description_lenght="300", product_photos_qty="1",
                 product_weight_g=weight, product_length_cm=length, product_height_cm=height,
                 product_width_cm=width)


def _purchase(k: int) -> datetime:
    """Purchase time of clean order k: the last JULY_2018_DELIVERED orders fall in July 2018,
    the rest cycle through Jan 2017 - Jun 2018 (18 months), on day 3 + k % 20 at 10:00."""
    if k >= N_ORDERS - JULY_2018_DELIVERED:
        return datetime(2018, 7, 2 + k % 5, 10, 0)
    month = k % 18
    return datetime(2017 + (month // 12), month % 12 + 1, 3 + k % 20, 10, 0)


def clean_dataset() -> Dataset:
    """A consistent dataset in which every generic check finds nothing (see CLEAN_NONZERO)."""
    ds = Dataset()
    for zip_prefix, (state, city, lat, lng) in ZIPS.items():
        for dlat, dlng in ((0.0, 0.0), (0.004, -0.003), (-0.003, 0.005)):
            ds.add_geo(zip_prefix, state, city, lat + dlat, lng + dlng)
    for category, english in CATEGORIES:
        ds.add("product_category_name_translation", product_category_name=category,
               product_category_name_english=english)
    for product_id, category, weight, length, height, width in PRODUCTS:
        ds.add_product(product_id, category, str(weight), str(length), str(height), str(width))
    for seller_id, zip_prefix in SELLERS:
        state, city, _, _ = ZIPS[zip_prefix]
        ds.add("olist_sellers", seller_id=seller_id, seller_zip_code_prefix=zip_prefix, seller_city=city,
               seller_state=state)
    for k in range(N_ORDERS):
        zip_prefix = CUSTOMER_ZIPS[k % len(CUSTOMER_ZIPS)]
        state, city, _, _ = ZIPS[zip_prefix]
        customer_id, order_id = f"C{k + 1:03d}", f"O{k + 1:03d}"
        ds.add_customer(customer_id, zip_prefix, state, city)
        seller = SELLERS[k % len(SELLERS)][0]
        items = [(PRODUCTS[k % len(PRODUCTS)][0], seller, 100.0 + k, 20.0 + k % 7)]
        if k % 4 == 0:                                       # every 4th order has a second item, same seller
            items.append((PRODUCTS[(k + 3) % len(PRODUCTS)][0], seller, 50.0, 10.0))
        ds.add_order(order_id, customer_id, _purchase(k), items=items, review_id=f"R{k + 1:03d}")
    return ds


# Check rows of dq.v_check whose clean value is not 0, and why. Everything else must be 0 on clean data.
CLEAN_NONZERO = {
    ("S12", "stg.category_translation.is_manual"): 2,                   # the 2 manual rows added in stg (S12)
    ("S15", "core.fact_order.multi_seller_orders_vs_1278"): 1278,       # |0 - 1278|: calibrated to real Olist
    ("S17", "core.fact_order.last_month_shipped_vs_60"): 60,            # |0 - 60|
    ("S17", "core.fact_order.last_month_delivered_vs_6159"): 6159 - JULY_2018_DELIVERED,
}

MARCH_2018 = datetime(2018, 3, 10, 10, 0)


def _std_items(seller: str = "S01", product: str = "P01") -> list[tuple[str, str, float, float]]:
    return [(product, seller, 120.0, 25.0)]


def dirty_dataset() -> Dataset:
    """clean_dataset() plus one planted defect per data-detectable check (keys of PLANTED).

    Each defect lives on new rows (new customer D<nn>, order X<nn>) so it cannot disturb another check.
    """
    ds = clean_dataset()

    def new_order(n: int, zip_prefix: str = "01001", **kw) -> str:
        state, city, _, _ = ZIPS[zip_prefix]
        customer_id, order_id = f"D{n:02d}", f"X{n:02d}"
        ds.add_customer(customer_id, zip_prefix, state, city)
        kw.setdefault("items", _std_items())
        ds.add_order(order_id, customer_id, kw.pop("purchase", MARCH_2018 + timedelta(days=n)), **kw)
        return order_id

    # S02: a review whose review_id repeats an existing one (other order) / a second review for order O001
    x = new_order(1)
    ds.add_review("R005", x, MARCH_2018 + timedelta(days=8), MARCH_2018 + timedelta(days=9))
    ds.add_review("R900", "O001", datetime(2017, 1, 5), datetime(2017, 1, 6))
    # S04: an order without items (canceled) / a delivered order without a payment row
    new_order(2, status="canceled", carrier=None, delivered=None, items=[], payment=0.0)
    new_order(3, payment=None)
    # S06: delivered without delivery date / without carrier date / without approval; canceled but delivered
    new_order(4, delivered=None)
    new_order(5, carrier=None)
    new_order(6, approved=None)
    new_order(7, status="canceled")
    # S07 (FLAG): carrier before purchase (approval kept earlier still) / carrier before approval /
    # delivered before carrier
    p = MARCH_2018 + timedelta(days=8)
    new_order(8, purchase=p, approved=p - timedelta(days=2), carrier=p - timedelta(days=1))
    p = MARCH_2018 + timedelta(days=9)
    new_order(9, purchase=p, approved=p + timedelta(days=2), carrier=p + timedelta(days=1))
    p = MARCH_2018 + timedelta(days=10)
    new_order(10, purchase=p, carrier=p + timedelta(days=5), delivered=p + timedelta(days=3))
    # S08: estimated delivery date carries a time part
    new_order(11, estimated="2018-04-02 12:30:00")
    # S09: shipping limit more than 60 days after purchase
    p = MARCH_2018 + timedelta(days=12)
    new_order(12, purchase=p, limits=[p + timedelta(days=90)])
    # S10: an item with zero freight
    new_order(13, items=[("P02", "S01", 80.0, 0.0)])
    # S11 / S12: products with missing weight, zero weight, missing dimensions, missing category (unsold)
    ds.add_product("PX1", "beleza_saude", "", "20", "10", "15")
    ds.add_product("PX2", "beleza_saude", "0", "20", "10", "15")
    ds.add_product("PX3", "esporte_lazer", "900", "", "20", "20")
    ds.add_product("PX4", "", "700", "20", "20", "20")
    # S13: payment differs from price + freight by more than R$ 1
    new_order(14, payment=150.0)
    # G2 (row 37): a customer zip that resolves nowhere (state AC has no geolocation points, cep3 699 unused)
    ds.add_customer("D15", "69900", "AC", "rio branco")
    # G2 (row 38): a delivered base-year shipment whose customer zip resolves only by its cep3 median
    ds.add_customer("D16", "01099", "SP", "sao paulo")
    ds.add_order("X16", "D16", MARCH_2018 + timedelta(days=16), items=_std_items("S02"))
    # G3: a geolocation point outside the Brazil box (for an existing prefix)
    ds.add_geo("01001", "SP", "sao paulo", 10.5, -46.63)
    # G4: a used prefix whose points spread more than 50 km (p95 distance to the prefix median)
    ds.add_geo("22001", "RJ", "niteroi", -22.40, -43.10)
    ds.add_geo("22001", "RJ", "niteroi", -23.40, -43.10)
    ds.add_customer("D17", "22001", "RJ", "niteroi")
    # G5: a used prefix with points in two states / a seller whose stated state is not the prefix's state
    ds.add_geo("30002", "MG", "contagem", -19.93, -44.05)
    ds.add_geo("30002", "MG", "contagem", -19.94, -44.06)
    ds.add_geo("30002", "SP", "contagem", -19.935, -44.055)
    ds.add_customer("D18", "30002", "MG", "contagem")
    ds.add("olist_sellers", seller_id="S90", seller_zip_code_prefix="50001", seller_city="recife",
           seller_state="PB")
    # G7: an exact duplicate geolocation row
    ds.rows("olist_geolocation").append(dict(ds.rows("olist_geolocation")[0]))
    # S14: one order-seller shipment whose two items carry different shipping deadlines
    p = MARCH_2018 + timedelta(days=19)
    new_order(19, purchase=p, items=[("P01", "S03", 60.0, 12.0), ("P03", "S03", 70.0, 14.0)],
              limits=[p + timedelta(days=4), p + timedelta(days=6)])
    # S15: one multi-seller order (lowers |multi-seller orders - 1278| by 1)
    new_order(20, items=[("P01", "S01", 60.0, 12.0), ("P04", "S04", 90.0, 18.0)])
    # S17: one order of the last analysis month still 'shipped' (lowers |shipped - 60| by 1)
    p = datetime(2018, 7, 20, 10, 0)
    new_order(21, purchase=p, status="shipped", delivered=None)
    # S17: one more delivered order of the last analysis month (lowers |delivered - 6159| by 1)
    new_order(23, purchase=datetime(2018, 7, 21, 10, 0))
    # S18: the top customer city of a new state (CE) has a label with a non a-z character
    ds.add_geo("60001", "CE", "fortaleza", -3.73, -38.52)
    ds.add_geo("60001", "CE", "fortaleza", -3.731, -38.523)
    ds.add_customer("D22", "60001", "CE", "maracana\u00fa")
    ds.add_order("X22", "D22", MARCH_2018 + timedelta(days=22), items=_std_items("S01"))
    return ds


# (check_id, object) -> (severity, rows_failed(dirty) - rows_failed(clean)). Every other check row must not move.
# A negative change: the row reports |count - calibrated Olist count| and the planted row brings count closer.
PLANTED = {
    ("S02", "raw.olist_order_reviews.duplicate_review_id_rows"): ("FLAG", 1),
    ("S02", "stg.order_reviews.orders_with_multiple_reviews"): ("FLAG", 1),
    ("S04", "stg.orders.without_items"): ("FLAG", 1),
    ("S04", "stg.orders.without_payment"): ("FLAG", 1),
    ("S06", "stg.orders.flg_delivered_no_date"): ("FLAG", 1),
    ("S06", "stg.orders.flg_delivered_no_carrier_date"): ("FLAG", 1),
    ("S06", "stg.orders.flg_delivered_no_approval"): ("FLAG", 1),
    ("S06", "stg.orders.flg_canceled_with_delivery"): ("FLAG", 1),
    ("S07", "stg.orders.flg_carrier_before_purchase"): ("FLAG", 1),
    ("S07", "stg.orders.flg_carrier_before_approved"): ("FLAG", 1),
    ("S07", "stg.orders.flg_delivered_before_carrier"): ("FLAG", 1),
    ("S08", "raw.olist_orders.estimated_date_with_time_part"): ("INFO", 1),
    ("S09", "stg.order_items.flg_shipping_limit_outlier(shipments)"): ("FLAG", 1),
    ("S10", "stg.order_items.flg_freight_zero"): ("FLAG", 1),
    ("S11", "stg.products.flg_weight_missing"): ("FLAG", 1),
    ("S11", "stg.products.flg_weight_zero"): ("FLAG", 1),
    ("S11", "stg.products.flg_dims_missing"): ("FLAG", 1),
    ("S12", "stg.products.flg_category_missing"): ("INFO", 1),
    ("S13", "stg.order_payments.orders_differ_over_1_real"): ("INFO", 1),
    ("G2", "core.dim_geo_zip.used_prefixes_unresolved"): ("BLOCK", 1),
    ("G2", "base_year_delivered_shipments.not_prefix_median_both_ends"): ("BLOCK", 1),
    ("G3", "stg.geolocation.flg_out_of_bounds"): ("FLAG", 1),
    ("G4", "core.dim_geo_zip.flg_wide_spread(used)"): ("FLAG", 1),
    ("G5", "core.dim_geo_zip.flg_multi_state(used)"): ("FLAG", 1),
    ("G5", "core.dim_geo_zip.flg_seller_state_mismatch(used)"): ("FLAG", 1),
    ("G7", "stg.geolocation.flg_exact_duplicate"): ("INFO", 1),
    ("S14", "core.fact_order_item.shipments_with_2plus_deadlines"): ("BLOCK", 1),
    ("S15", "core.fact_order.multi_seller_orders_vs_1278"): ("FLAG", -1),
    ("S17", "core.fact_order.last_month_shipped_vs_60"): ("FLAG", -1),
    ("S17", "core.fact_order.last_month_delivered_vs_6159"): ("FLAG", -1),
    ("S18", "core.hub_candidate.city_label_other_characters"): ("INFO", 1),
}


def _dup(table: str, index: int = 0, **changes: str):
    def plant(ds: Dataset) -> None:
        row = dict(ds.rows(table)[index])
        row.update(changes)
        ds.rows(table).append(row)
    return plant


def _set(table: str, index: int, **changes: str):
    def plant(ds: Dataset) -> None:
        ds.rows(table)[index].update(changes)
    return plant


@dataclass(frozen=True)
class ConstraintDefect:
    """A defect that a stg constraint must reject: build-sql stops in `sql_file` with `message`."""

    check_id: str
    object: str
    name: str
    plant: object
    sql_file: str
    message: str


DUP_KEY = "duplicate key value violates unique constraint"
FK = "violates foreign key constraint"
CHECK = "violates check constraint"
STG_22, STG_23 = "22_stg_customers_sellers.sql", "23_stg_orders.sql"
STG_24, STG_25, STG_26 = "24_stg_category_products.sql", "25_stg_order_items.sql", "26_stg_payments_reviews.sql"

CONSTRAINT_DEFECTS = [
    ConstraintDefect("S01", "stg.customers.customer_id", "duplicate customer_id",
                     _dup("olist_customers"), STG_22, DUP_KEY),
    ConstraintDefect("S01", "stg.sellers.seller_id", "duplicate seller_id",
                     _dup("olist_sellers"), STG_22, DUP_KEY),
    ConstraintDefect("S01", "stg.orders.order_id", "duplicate order_id",
                     _dup("olist_orders"), STG_23, DUP_KEY),
    ConstraintDefect("S01", "stg.products.product_id", "duplicate product_id",
                     _dup("olist_products"), STG_24, DUP_KEY),
    ConstraintDefect("S01", "stg.order_items.(order_id,order_item_id)", "duplicate (order_id, order_item_id)",
                     _dup("olist_order_items", product_id="P02"), STG_25, DUP_KEY),
    ConstraintDefect("S01", "stg.order_payments.(order_id,payment_sequential)",
                     "duplicate (order_id, payment_sequential)", _dup("olist_order_payments"), STG_26, DUP_KEY),
    # An item of an unknown order has no purchase time, so its NOT NULL outlier flag fails before the FK.
    ConstraintDefect("S03", "stg.order_items.order_id->stg.orders", "item -> unknown order",
                     _dup("olist_order_items", order_id="NO_SUCH_ORDER"), STG_25,
                     'null value in column "flg_shipping_limit_outlier"'),
    ConstraintDefect("S03", "stg.order_items.product_id->stg.products", "item -> unknown product",
                     _dup("olist_order_items", order_item_id="9", product_id="NO_SUCH_PRODUCT"), STG_25, FK),
    ConstraintDefect("S03", "stg.order_items.seller_id->stg.sellers", "item -> unknown seller",
                     _dup("olist_order_items", order_item_id="9", seller_id="NO_SUCH_SELLER"), STG_25, FK),
    ConstraintDefect("S03", "stg.orders.customer_id->stg.customers", "order -> unknown customer",
                     _set("olist_orders", 0, customer_id="NO_SUCH_CUSTOMER"), STG_23, FK),
    ConstraintDefect("S03", "stg.order_payments.order_id->stg.orders", "payment -> unknown order",
                     _set("olist_order_payments", 0, order_id="NO_SUCH_ORDER"), STG_26, FK),
    ConstraintDefect("S03", "stg.order_reviews.order_id->stg.orders", "review -> unknown order",
                     _set("olist_order_reviews", 0, order_id="NO_SUCH_ORDER"), STG_26, FK),
    ConstraintDefect("S05", "stg.customers.zip_prefix", "customer zip not 5 digits",
                     _set("olist_customers", 0, customer_zip_code_prefix="0100A"), STG_22, CHECK),
    ConstraintDefect("S05", "stg.sellers.zip_prefix", "seller zip not 5 digits",
                     _set("olist_sellers", 0, seller_zip_code_prefix="1300"), STG_22, CHECK),
    ConstraintDefect("S07", "stg.orders.delivered_before_purchase", "delivered before purchase",
                     _set("olist_orders", 0, order_delivered_customer_date="2016-12-31 09:00:00"), STG_23, CHECK),
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_manifest(root: Path, rows: dict[str, int]) -> None:
    """config/raw_files.yaml for the CSVs now in root/data/raw: size and SHA-256 from disk, rows as given."""
    raw_dir = root / "data" / "raw"
    entries = [{"table": table, "file": FILES[table], "size_bytes": (raw_dir / FILES[table]).stat().st_size,
                "sha256": _sha256(raw_dir / FILES[table]), "rows": rows[table]} for table in COLUMNS]
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "raw_files.yaml").write_text(
        "# synthetic fixture manifest, written by tests/integration/synth_olist.py\n"
        + yaml.safe_dump({"files": entries}, sort_keys=False), encoding="utf-8")


def write_dataset(ds: Dataset, root: Path, repo: Path) -> Path:
    """Make `root` a throw-away project root: sql/ copied from `repo`, the 9 CSVs in data/raw and a
    config/raw_files.yaml that matches them (size, SHA-256, rows). Returns root."""
    if (root / "sql").exists():
        shutil.rmtree(root / "sql")
    shutil.copytree(repo / "sql", root / "sql")
    (root / "pyproject.toml").write_text("# fixture project root\n", encoding="utf-8")
    raw_dir = root / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for table, columns in COLUMNS.items():
        with (raw_dir / FILES[table]).open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(columns)
            writer.writerows([row[c] for c in columns] for row in ds.rows(table))
    write_manifest(root, {table: len(ds.rows(table)) for table in COLUMNS})
    return root
