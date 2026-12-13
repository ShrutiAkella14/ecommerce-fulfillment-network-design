"""Phase 11 (spec Sec. 21 step 19): export the frozen runs to outputs/tables/*.csv and outputs/run_manifest.json.

The frozen runs are listed in config/final_runs.yaml. The export reads the database only, never writes to it.
- One CSV per model.* table holding the frozen runs' rows, plus the aggregate marts. Rows of other runs are left out.
- Tables are deterministic: rows sorted by primary key in Python (code-point order, not the database collation),
  floats in shortest round-trip form, numerics as stored, LF line ends. Exporting twice from the same database
  gives byte-identical files.
- Timestamps live only in the manifest: model_run.csv leaves out started_at / finished_at, and the manifest's
  "export" block (export time, commit, clean tree) is the only part that differs between two exports.
- Refused before anything is written: a frozen run that is missing, not PASS or not the listed command; and any
  exported row that points at a run outside the frozen set (a *_run_id column, or a run_id-valued snapshot row).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import platform
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from importlib import metadata
from pathlib import Path

import psycopg
import yaml
from psycopg import sql as pgsql

from hubnet import __version__

FINAL_RUNS = Path("config") / "final_runs.yaml"
OUT_DIR = Path("outputs")
TABLES_DIR = "tables"
MANIFEST = "run_manifest.json"
COMMANDS = ("fit-freight", "fit-transit", "forecast", "inputs", "sensitivity", "scenarios", "no-speedup", "kpis")
MARTS = ("demand_monthly_region", "demand_monthly_state", "lane_state_base_year", "service_monthly_region",
         "seller_dispatch", "late_vs_review", "origin_concentration", "freight_band", "od_flow_base_year")
EXCLUDED = (
    {"table": "mart.shipment_model_frame", "reason": "one row per shipment (order x seller): not an aggregate"},
    {"table": "mart.lane_exceptions", "reason": "view over mart.lane_state_base_year; its rows are in that file"},
    {"table": "model.* rows of other runs", "reason": "only the runs in config/final_runs.yaml are exported"},
)
RUN_TIMES = ("started_at", "finished_at")
PACKAGES = ("pandas", "numpy", "pulp", "highspy", "psycopg", "SQLAlchemy", "statsmodels", "PyYAML", "matplotlib")


class ExportError(ValueError):
    """The export cannot be made as asked; nothing has been written."""


@dataclass(frozen=True)
class FinalRun:
    run_id: int
    command: str
    role: str


@dataclass(frozen=True)
class TableData:
    source: str                     # schema.table
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]         # sorted

    @property
    def file(self) -> str:
        schema, table = self.source.split(".")
        return f"{schema}_{table}.csv"


def load_final_runs(root: Path) -> list[FinalRun]:
    """config/final_runs.yaml -> the frozen runs, validated (unique ids, known commands, every command present)."""
    path = root / FINAL_RUNS
    if not path.is_file():
        raise ExportError(f"{FINAL_RUNS.as_posix()} not found")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = data.get("runs") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise ExportError(f"{FINAL_RUNS.as_posix()}: expected a non-empty list under 'runs'")
    runs = []
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict) or set(item) != {"run_id", "command", "role"}:
            raise ExportError(f"{FINAL_RUNS.as_posix()} entry {i}: expected exactly run_id, command and role")
        run_id, command, role = item["run_id"], item["command"], item["role"]
        if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id <= 0:
            raise ExportError(f"{FINAL_RUNS.as_posix()} entry {i}: run_id must be a positive integer")
        if command not in COMMANDS:
            raise ExportError(f"{FINAL_RUNS.as_posix()} entry {i}: unknown command {command!r}")
        if not isinstance(role, str) or not role.strip():
            raise ExportError(f"{FINAL_RUNS.as_posix()} entry {i}: role must be a non-empty text")
        runs.append(FinalRun(run_id, command, role.strip()))
    ids = [r.run_id for r in runs]
    if len(set(ids)) != len(ids):
        raise ExportError(f"{FINAL_RUNS.as_posix()}: a run_id is listed twice")
    missing = [c for c in COMMANDS if c not in {r.command for r in runs}]
    if missing:
        raise ExportError(f"{FINAL_RUNS.as_posix()}: no run for {', '.join(missing)}")
    return sorted(runs, key=lambda r: r.run_id)


def cell(value) -> str:
    """One CSV cell, deterministic: '' for NULL, true/false, shortest round-trip floats, numerics as stored."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value) if math.isfinite(value) else {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity"}[repr(value)]
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def csv_bytes(columns: Sequence[str], rows: Iterable[Sequence]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for row in rows:
        w.writerow([cell(v) for v in row])
    return buf.getvalue().encode("utf-8")


def _sort_key(positions: Sequence[int]):
    def key(row):
        return tuple((row[i] is None, row[i] if row[i] is not None else 0) for i in positions)
    return key


def primary_key(conn: psycopg.Connection, schema: str, table: str) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY array_position(i.indkey::int2[], a.attnum)",
        (f"{schema}.{table}",)).fetchall()]


def read_table(conn: psycopg.Connection, schema: str, table: str, run_ids: Sequence[int] | None,
               drop: Sequence[str] = ()) -> TableData:
    """All columns except `drop`, in table order; only the rows of `run_ids` when given; sorted by primary key."""
    columns = [c for c in _columns(conn, schema, table) if c not in drop]
    query = pgsql.SQL("SELECT {} FROM {}").format(
        pgsql.SQL(", ").join(map(pgsql.Identifier, columns)), pgsql.Identifier(schema, table))
    if run_ids is not None:
        query += pgsql.SQL(" WHERE run_id = ANY({})").format(pgsql.Literal(sorted(run_ids)))
    rows = conn.execute(query).fetchall()
    pk = [c for c in primary_key(conn, schema, table) if c in columns] or columns
    rows.sort(key=_sort_key([columns.index(c) for c in pk]))
    return TableData(f"{schema}.{table}", tuple(columns), tuple(map(tuple, rows)))


def _columns(conn: psycopg.Connection, schema: str, table: str) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position", (schema, table)).fetchall()]


def model_tables(conn: psycopg.Connection) -> list[str]:
    """model.* base tables with a run_id column; model.run (exported on its own) and model.final_run (the frozen
    list itself, committed as config/final_runs.yaml, Phase 12) are left out."""
    return [r[0] for r in conn.execute(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
        "USING (table_schema, table_name) WHERE t.table_type = 'BASE TABLE' AND c.table_schema = 'model' "
        "AND c.column_name = 'run_id' AND c.table_name NOT IN ('run', 'final_run') ORDER BY 1").fetchall()]


def check_runs(stored: Mapping[int, Mapping], final: Sequence[FinalRun]) -> list[str]:
    """Problems with the frozen runs as stored: missing, not PASS, or another command."""
    problems = []
    for r in final:
        s = stored.get(r.run_id)
        if s is None:
            problems.append(f"run {r.run_id} ({r.command}) is not in model.run")
        elif s["command"] != r.command:
            problems.append(f"run {r.run_id} is a {s['command']} run, not {r.command}")
        elif s["status"] != "PASS":
            problems.append(f"run {r.run_id} ({r.command}) is {s['status'] or 'unfinished'}, not PASS")
    return problems


def referenced_runs(tables: Iterable[TableData]) -> dict[int, set[str]]:
    """Run ids the exported rows point at (other than their own run_id) -> where they were seen."""
    seen: dict[int, set[str]] = {}
    for t in tables:
        cols = list(t.columns)
        refs = [i for i, c in enumerate(cols) if c.endswith("_run_id")]
        snap = ("param_key" in cols and "unit" in cols and "value" in cols)
        for row in t.rows:
            for i in refs:
                if row[i] is not None:
                    seen.setdefault(int(row[i]), set()).add(f"{t.source}.{cols[i]}")
            if snap and row[cols.index("unit")] == "run_id" and row[cols.index("value")] is not None:
                seen.setdefault(int(row[cols.index("value")]), set()).add(
                    f"{t.source} {row[cols.index('param_key')]}")
    return seen


def status_counts(tables: Iterable[TableData]) -> dict[str, dict[str, dict[str, int]]]:
    """For every exported model table with a status column: {table: {run_id: {status: rows}}}."""
    out: dict[str, dict[str, dict[str, int]]] = {}
    for t in tables:
        if not t.source.startswith("model.") or "status" not in t.columns or "run_id" not in t.columns:
            continue
        si, ri = t.columns.index("status"), t.columns.index("run_id")
        per: dict[str, dict[str, int]] = {}
        for row in t.rows:
            d = per.setdefault(str(row[ri]), {})
            d[str(row[si])] = d.get(str(row[si]), 0) + 1
        out[t.source] = {k: dict(sorted(v.items())) for k, v in sorted(per.items(), key=lambda kv: int(kv[0]))}
    return out


def _git(root: Path, *args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True,
                              timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def git_state(root: Path) -> tuple[str | None, bool | None]:
    """(short HEAD, tree clean outside outputs/); (None, None) without git."""
    head = _git(root, "rev-parse", "--short", "HEAD")
    if head is None:
        return None, None
    changes = _git(root, "status", "--porcelain", "--untracked-files=all", "--", ".", ":(exclude)outputs")
    return head, (changes == "") if changes is not None else None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config_hashes(root: Path) -> dict[str, str]:
    """sha256 of every config/*.yaml (line ends normalised to LF)."""
    return {p.relative_to(root).as_posix(): _sha(p.read_bytes().replace(b"\r\n", b"\n"))
            for p in sorted((root / "config").glob("*.yaml"))}


def package_versions() -> dict[str, str | None]:
    out = {}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def solver_settings(base) -> dict:
    """The solver block of config/base.yaml as loaded (CN-80)."""
    return {"name": base.solver, "time_limit_s": base.time_limit_s, "gap_rel": base.gap_rel,
            "threads": base.threads, "seed": base.seed}


@dataclass
class Export:
    tables: list[TableData]
    files: dict[str, bytes]          # file name -> CSV bytes
    manifest: dict


def build_export(conn: psycopg.Connection, root: Path, final: Sequence[FinalRun], marts: Sequence[str] = MARTS,
                 solver: Mapping | None = None, now: datetime | None = None) -> Export:
    """Read everything and build the files in memory; raises ExportError before anything is written."""
    conn.execute("SET TIME ZONE 'UTC'")
    ids = [r.run_id for r in final]
    stored = {r[0]: {"command": r[1], "status": r[2], "note": r[3], "git_commit": r[4], "hubnet_version": r[5],
                     "started_at": r[6], "finished_at": r[7]}
              for r in conn.execute("SELECT run_id, command, status, note, git_commit, hubnet_version, started_at, "
                                    "finished_at FROM model.run WHERE run_id = ANY(%s)", (ids,)).fetchall()}
    problems = check_runs(stored, final)
    if problems:
        raise ExportError("; ".join(problems))
    existing = {r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart'").fetchall()}
    absent = [m for m in marts if m not in existing]
    if absent:
        raise ExportError(f"mart table(s) not built: {', '.join(absent)}; run: hubnet build-sql")
    tables = [read_table(conn, "model", "run", ids, drop=RUN_TIMES)]
    tables += [read_table(conn, "model", t, ids) for t in model_tables(conn)]
    tables += [read_table(conn, "mart", m, None) for m in marts]
    outside = {run: where for run, where in referenced_runs(tables).items() if run not in ids}
    if outside:
        first = sorted(outside)[:5]
        raise ExportError("exported rows point at runs outside config/final_runs.yaml: "
                          + "; ".join(f"run {r} ({', '.join(sorted(outside[r])[:2])})" for r in first))
    files = {t.file: csv_bytes(t.columns, t.rows) for t in tables}
    head, clean = git_state(root)
    role = {r.run_id: r.role for r in final}
    manifest = {
        "schema_version": 1,
        "export": {"exported_at": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
                   "commit": head, "tree_clean": clean},
        "hubnet_version": __version__,
        "python": platform.python_version(),
        "packages": package_versions(),
        "solver": dict(solver or {}),
        "config_sha256": config_hashes(root),
        "runs": [{"run_id": rid, "command": stored[rid]["command"], "role": role[rid],
                  "status": stored[rid]["status"], "note": stored[rid]["note"],
                  "git_commit": stored[rid]["git_commit"], "hubnet_version": stored[rid]["hubnet_version"],
                  "started_at": cell(stored[rid]["started_at"]), "finished_at": cell(stored[rid]["finished_at"]),
                  "duration_s": (round((stored[rid]["finished_at"] - stored[rid]["started_at"]).total_seconds(), 1)
                                 if stored[rid]["finished_at"] else None)} for rid in ids],
        "status_counts": status_counts(tables),
        "tables": [{"file": t.file, "source": t.source, "rows": len(t.rows), "columns": list(t.columns),
                    "sha256": _sha(files[t.file])} for t in tables],
        "excluded": list(EXCLUDED),
    }
    return Export(tables, files, manifest)


def manifest_bytes(manifest: Mapping) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def write_export(exp: Export, out: Path) -> None:
    """Write the CSVs and the manifest; CSVs in outputs/tables that this export does not produce are removed."""
    tdir = out / TABLES_DIR
    tdir.mkdir(parents=True, exist_ok=True)
    for stale in tdir.glob("*.csv"):
        if stale.name not in exp.files:
            stale.unlink()
    for name, data in exp.files.items():
        (tdir / name).write_bytes(data)
    (out / MANIFEST).write_bytes(manifest_bytes(exp.manifest))


def compare_export(exp: Export, out: Path) -> list[str]:
    """Differences between a fresh export and the files in `out` (the manifest's 'export' block is ignored)."""
    diffs = []
    tdir = out / TABLES_DIR
    on_disk = {p.name for p in tdir.glob("*.csv")} if tdir.is_dir() else set()
    for name in sorted(set(exp.files) | on_disk):
        if name not in on_disk:
            diffs.append(f"{name}: missing in {tdir.as_posix()}")
        elif name not in exp.files:
            diffs.append(f"{name}: on disk but not produced by this export")
        elif (tdir / name).read_bytes() != exp.files[name]:
            diffs.append(f"{name}: content differs")
    path = out / MANIFEST
    if not path.is_file():
        diffs.append(f"{MANIFEST}: missing")
    else:
        old = json.loads(path.read_text(encoding="utf-8"))
        new = json.loads(manifest_bytes(exp.manifest))
        diffs += [f"{MANIFEST}: '{k}' differs" for k in sorted((set(old) | set(new)) - {"export"})
                  if old.get(k) != new.get(k)]
    return diffs


def export_lines(exp: Export) -> list[str]:
    lines = [f"{'file':<36} {'rows':>9}"]
    lines += [f"{t.file:<36} {len(t.rows):>9,}" for t in exp.tables]
    runs = ", ".join(str(r["run_id"]) for r in exp.manifest["runs"])
    total = sum(len(t.rows) for t in exp.tables)
    lines.append(f"{len(exp.tables)} tables, {total:,} rows; runs {runs}")
    return lines
