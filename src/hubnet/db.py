"""Database access. The only module in hubnet that talks to PostgreSQL.

Connection settings come from the standard PostgreSQL environment variables
(PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD), loaded from the project's
.env file. The password is never logged or printed.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
from dotenv import find_dotenv, load_dotenv
from psycopg import sql as pgsql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

logger = logging.getLogger(__name__)

REQUIRED_SETTINGS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")
UTF8_BOM = b"\xef\xbb\xbf"


class DatabaseConfigError(RuntimeError):
    """Raised when a required connection setting is missing."""


class SqlFileError(RuntimeError):
    """Raised when a SQL file fails; the message names the file and the database error."""


def load_settings() -> dict[str, str]:
    """Load .env (searching upward from the current folder) and return the five PG settings.

    Settings already present in the environment win over .env (override=False),
    so CI can supply its own values without a .env file.
    """
    load_dotenv(find_dotenv(usecwd=True), override=False)
    missing = [name for name in REQUIRED_SETTINGS if not os.environ.get(name)]
    if missing:
        raise DatabaseConfigError(
            "Missing database settings: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill in the values."
        )
    return {name: os.environ[name] for name in REQUIRED_SETTINGS}


def connect(dbname: str | None = None) -> psycopg.Connection:
    """Open a psycopg connection using the .env settings; `dbname` replaces PGDATABASE for this connection."""
    s = load_settings()
    dbname = dbname or s["PGDATABASE"]
    logger.info("Connecting to %s@%s:%s/%s", s["PGUSER"], s["PGHOST"], s["PGPORT"], dbname)
    return psycopg.connect(
        host=s["PGHOST"],
        port=s["PGPORT"],
        dbname=dbname,
        user=s["PGUSER"],
        password=s["PGPASSWORD"],
    )


def get_engine() -> Engine:
    """Create a SQLAlchemy engine for pandas. URL.create escapes special characters safely."""
    s = load_settings()
    url = URL.create(
        drivername="postgresql+psycopg",
        username=s["PGUSER"],
        password=s["PGPASSWORD"],
        host=s["PGHOST"],
        port=int(s["PGPORT"]),
        database=s["PGDATABASE"],
    )
    return create_engine(url)


def read_sql(sql: str, params: Mapping[str, Any] | None = None) -> pd.DataFrame:
    """Run a query and return the result as a DataFrame."""
    engine = get_engine()
    try:
        with engine.connect() as conn:
            return pd.read_sql(text(sql), conn, params=dict(params or {}))
    finally:
        engine.dispose()


def execute_file(conn: psycopg.Connection, path: Path) -> None:
    """Run every statement in a SQL file on an open connection (no parameters, same transaction)."""
    logger.info("Running %s", path.name)
    try:
        conn.execute(path.read_text(encoding="utf-8"))
    except psycopg.Error as exc:
        raise SqlFileError(f"{path.name}: {exc}") from exc


def table_columns(conn: psycopg.Connection, schema: str, table: str) -> list[str]:
    """Column names of a table, in table order."""
    rows = conn.execute(
        "select column_name from information_schema.columns "
        "where table_schema = %s and table_name = %s order by ordinal_position",
        (schema, table),
    ).fetchall()
    return [r[0] for r in rows]


def count_rows(conn: psycopg.Connection, schema: str, table: str) -> int:
    """Number of rows in a table."""
    query = pgsql.SQL("select count(*) from {}").format(pgsql.Identifier(schema, table))
    return conn.execute(query).fetchone()[0]


def copy_csv(conn: psycopg.Connection, schema: str, table: str, columns: Sequence[str], path: Path) -> None:
    """Stream a CSV file (first line = header) into a table with COPY. A UTF-8 byte-order mark is removed."""
    statement = pgsql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv, HEADER true)").format(
        pgsql.Identifier(schema, table),
        pgsql.SQL(", ").join(pgsql.Identifier(c) for c in columns),
    )
    with conn.cursor() as cur, cur.copy(statement) as copy, path.open("rb") as f:
        chunk = f.read(1 << 20).removeprefix(UTF8_BOM)
        while chunk:
            copy.write(chunk)
            chunk = f.read(1 << 20)
