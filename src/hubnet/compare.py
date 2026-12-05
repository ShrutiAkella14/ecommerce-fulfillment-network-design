"""Compare two databases built by the pipeline (Phase 10, CN-81 part B: reproduction and determinism).

Every base table of the data layers (raw, stg, ref, core, mart) is reduced to a fingerprint: its row
count and an order-independent hash of its rows (md5 of each row's text, sorted, hashed again). Model
results are compared per run: the caller maps each left run id to a right run id, and every column that
holds a run id (run_id, *_run_id) is replaced by that pairing's label, so two runs with different ids but
the same content give the same fingerprint; so is a `value` whose `unit` is 'run_id' (the source runs that
model.param_snapshot records). Columns that legitimately differ between runs are left out: load and run
timestamps, git commit, package version and solver wall-clock seconds (EXCLUDED).
"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg
from psycopg import sql as pgsql

from hubnet import db

DATA_SCHEMAS = ("raw", "stg", "ref", "core", "mart")
EXCLUDED = {"_loaded_at", "started_at", "finished_at", "git_commit", "hubnet_version", "solve_seconds"}


class CompareError(RuntimeError):
    """Raised when the comparison cannot be made (bad run pairing, run missing on one side)."""


@dataclass(frozen=True)
class Fingerprint:
    table: str
    rows: int
    digest: str


@dataclass(frozen=True)
class TableDiff:
    table: str
    left: Fingerprint | None
    right: Fingerprint | None

    @property
    def same(self) -> bool:
        return (self.left is not None and self.right is not None
                and (self.left.rows, self.left.digest) == (self.right.rows, self.right.digest))


def parse_pairs(items: list[str]) -> dict[int, int]:
    """'116=1' style items -> {116: 1}. Each side may appear only once."""
    pairs: dict[int, int] = {}
    for item in items:
        left, sep, right = item.partition("=")
        if not sep or not left.strip().isdigit() or not right.strip().isdigit():
            raise CompareError(f"run pair {item!r}: expected LEFT=RIGHT with two run ids, e.g. 116=1")
        pairs[int(left)] = int(right)
    if len(pairs) != len(items) or len(set(pairs.values())) != len(pairs):
        raise CompareError("each run id may appear only once on each side")
    return pairs


def is_run_column(name: str) -> bool:
    return name == "run_id" or name.endswith("_run_id")


def _label(expr: pgsql.Composable, labels: dict[int, str]) -> pgsql.Composable:
    cases = pgsql.SQL(" ").join(
        pgsql.SQL("WHEN {} THEN {}").format(pgsql.Literal(run), pgsql.Literal(label))
        for run, label in sorted(labels.items()))
    return pgsql.SQL("CASE {} {} ELSE 'unpaired:' || {}::text END").format(expr, cases, expr)


def row_expression(columns: list[str], labels: dict[int, str] | None) -> pgsql.Composable:
    """The text of one row: kept columns in table order; run-id columns (and run-id values) replaced by labels."""
    parts = []
    for col in columns:
        if col in EXCLUDED:
            continue
        ident = pgsql.Identifier(col)
        if labels is not None and is_run_column(col):
            parts.append(_label(ident, labels))
        elif labels is not None and col == "value" and "unit" in columns:
            parts.append(pgsql.SQL("CASE WHEN {} = 'run_id' THEN {} ELSE {}::text END").format(
                pgsql.Identifier("unit"), _label(pgsql.SQL("{}::bigint").format(ident), labels), ident))
        else:
            parts.append(pgsql.SQL("{}::text").format(ident))
    return pgsql.SQL("ARRAY[{}]::text").format(pgsql.SQL(", ").join(parts))


def fingerprint(conn: psycopg.Connection, schema: str, table: str,
                runs: dict[int, str] | None = None) -> Fingerprint:
    """Row count and order-independent hash of a table; with `runs`, only the rows of those run ids."""
    columns = db.table_columns(conn, schema, table)
    where = pgsql.SQL("")
    if runs is not None:
        where = pgsql.SQL(" WHERE run_id = ANY({})").format(pgsql.Literal(sorted(runs)))
    query = pgsql.SQL(
        "SELECT count(*), coalesce(md5(string_agg(h, '' ORDER BY h)), '') "
        "FROM (SELECT md5({}) AS h FROM {} t{}) x"
    ).format(row_expression(columns, runs), pgsql.Identifier(schema, table), where)
    rows, digest = conn.execute(query).fetchone()
    return Fingerprint(f"{schema}.{table}", rows, digest)


def base_tables(conn: psycopg.Connection, schemas: tuple[str, ...]) -> list[tuple[str, str]]:
    return [tuple(r) for r in conn.execute(
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_type = 'BASE TABLE' AND table_schema = ANY(%s) ORDER BY 1, 2", (list(schemas),)).fetchall()]


def run_tables(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """model.* base tables that have a run_id column (model.run included)."""
    return [tuple(r) for r in conn.execute(
        "SELECT c.table_schema, c.table_name FROM information_schema.columns c "
        "JOIN information_schema.tables t USING (table_schema, table_name) "
        "WHERE t.table_type = 'BASE TABLE' AND c.table_schema = 'model' AND c.column_name = 'run_id' "
        "ORDER BY 1, 2").fetchall()]


def _check_runs(conn: psycopg.Connection, runs: list[int], side: str) -> dict[int, tuple[str, str]]:
    found = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT run_id, command, status FROM model.run WHERE run_id = ANY(%s)", (runs,)).fetchall()}
    missing = [r for r in runs if r not in found]
    if missing:
        raise CompareError(f"{side} database has no model run {', '.join(map(str, missing))}")
    return found


def compare(left_db: str, right_db: str, pairs: dict[int, int],
            schemas: tuple[str, ...] = DATA_SCHEMAS) -> list[TableDiff]:
    """Fingerprint the data tables of both databases, and the model rows of the paired runs."""
    with db.connect(left_db) as left, db.connect(right_db) as right:
        labels_left: dict[int, str] = {}
        labels_right: dict[int, str] = {}
        if pairs:
            lrun = _check_runs(left, list(pairs), "left")
            rrun = _check_runs(right, list(pairs.values()), "right")
            for lid, rid in pairs.items():
                if lrun[lid][0] != rrun[rid][0]:
                    raise CompareError(f"run {lid} is {lrun[lid][0]} but run {rid} is {rrun[rid][0]}")
            labels_left = {lid: f"{lrun[lid][0]}#{n}" for n, lid in enumerate(pairs, start=1)}
            labels_right = {rid: labels_left[lid] for lid, rid in pairs.items()}
        left_tables, right_tables = set(base_tables(left, schemas)), set(base_tables(right, schemas))
        diffs = [TableDiff(f"{schema}.{table}",
                           fingerprint(left, schema, table) if (schema, table) in left_tables else None,
                           fingerprint(right, schema, table) if (schema, table) in right_tables else None)
                 for schema, table in sorted(left_tables | right_tables)]
        if pairs:
            for schema, table in sorted(set(run_tables(left)) | set(run_tables(right))):
                lf = fingerprint(left, schema, table, labels_left)
                rf = fingerprint(right, schema, table, labels_right)
                if lf.rows or rf.rows:
                    diffs.append(TableDiff(f"{schema}.{table} (runs)", lf, rf))
    return diffs


def summary(diffs: list[TableDiff]) -> list[str]:
    lines = [f"{'TABLE':<44} {'LEFT ROWS':>12} {'RIGHT ROWS':>12}  RESULT"]
    for d in diffs:
        lrows = "-" if d.left is None else f"{d.left.rows:,}"
        rrows = "-" if d.right is None else f"{d.right.rows:,}"
        lines.append(f"{d.table:<44} {lrows:>12} {rrows:>12}  {'same' if d.same else 'DIFFERENT'}")
    differ = [d.table for d in diffs if not d.same]
    lines.append("")
    lines.append(f"{len(diffs) - len(differ)} of {len(diffs)} tables identical"
                 + (f"; DIFFERENT: {', '.join(differ)}" if differ else "."))
    return lines
