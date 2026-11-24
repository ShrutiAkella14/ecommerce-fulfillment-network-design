"""Database access. The only module in hubnet that talks to PostgreSQL.

Connection settings come from the standard PostgreSQL environment variables
(PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD), loaded from the project's
.env file. The password is never logged or printed.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Any

import pandas as pd
import psycopg
from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

logger = logging.getLogger(__name__)

REQUIRED_SETTINGS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")


class DatabaseConfigError(RuntimeError):
    """Raised when a required connection setting is missing."""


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


def connect() -> psycopg.Connection:
    """Open a psycopg connection using the .env settings."""
    s = load_settings()
    logger.info("Connecting to %s@%s:%s/%s", s["PGUSER"], s["PGHOST"], s["PGPORT"], s["PGDATABASE"])
    return psycopg.connect(
        host=s["PGHOST"],
        port=s["PGPORT"],
        dbname=s["PGDATABASE"],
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
