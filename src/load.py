"""LOAD: write the clean DataFrames into a relational database (SQLite or PostgreSQL).

Idempotent: we use an UPSERT (INSERT ... ON CONFLICT DO UPDATE). Running the
pipeline 10 times gives the same rows as running it once. A row is identified
by (city_id, observed_at); if it already exists, its values are updated
(forecast hours get replaced by newer forecasts, and later by real measurements).
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer,
    MetaData, PrimaryKeyConstraint, String, Table, create_engine, event, func, select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

import config

log = logging.getLogger(__name__)

metadata = MetaData()

dim_city = Table(
    "dim_city", metadata,
    Column("city_id", Integer, primary_key=True, autoincrement=True),
    Column("city_name", String(100), nullable=False, unique=True),
    Column("country", String(100)),
    Column("latitude", Float, nullable=False),
    Column("longitude", Float, nullable=False),
)


def _fact_table(name: str) -> Table:
    """weather_hourly and weather_current share exactly the same columns."""
    return Table(
        name, metadata,
        Column("city_id", Integer, ForeignKey("dim_city.city_id"), nullable=False),
        Column("observed_at", DateTime(timezone=True), nullable=False),  # always UTC
        Column("temperature_c", Float, nullable=False),
        Column("temperature_f", Float, nullable=False),
        Column("humidity_pct", Float),
        Column("wind_speed_kmh", Float),
        Column("precipitation_mm", Float),
        Column("weather_code", Integer),
        Column("weather_description", String(60)),
        Column("weather_category", String(30)),
        Column("is_forecast", Boolean, nullable=False),
        Column("ingested_at", DateTime(timezone=True), nullable=False),
        PrimaryKeyConstraint("city_id", "observed_at", name=f"pk_{name}"),
        CheckConstraint("humidity_pct IS NULL OR (humidity_pct BETWEEN 0 AND 100)", name=f"ck_{name}_humidity"),
        CheckConstraint("wind_speed_kmh IS NULL OR wind_speed_kmh >= 0", name=f"ck_{name}_wind"),
        CheckConstraint("precipitation_mm IS NULL OR precipitation_mm >= 0", name=f"ck_{name}_precip"),
        Index(f"ix_{name}_observed_at", "observed_at"),
    )


weather_hourly = _fact_table("weather_hourly")
weather_current = _fact_table("weather_current")

KEY = ["city_id", "observed_at"]
CHUNK_SIZE = 200  # rows per INSERT statement (keeps us under SQLite's variable limit)


def get_engine(url: str | None = None) -> Engine:
    url = url or config.DATABASE_URL
    if url.startswith("postgres://"):  # some hosting providers still give this old prefix
        url = "postgresql://" + url[len("postgres://"):]
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):  # SQLite ignores FKs unless asked
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    return engine


def init_db(engine: Engine) -> None:
    """Create the tables if they do not exist yet (safe to call every run)."""
    metadata.create_all(engine)


def _insert_for(engine: Engine):
    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif engine.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise NotImplementedError(f"Upsert is implemented for PostgreSQL and SQLite, not {engine.dialect.name}")
    return insert


def upsert(engine: Engine, table: Table, rows: list[dict], key_columns: list[str]) -> int:
    """Insert rows; on key conflict update the other columns. One transaction (all or nothing)."""
    if not rows:
        return 0
    insert = _insert_for(engine)
    with engine.begin() as conn:
        for start in range(0, len(rows), CHUNK_SIZE):
            stmt = insert(table).values(rows[start:start + CHUNK_SIZE])
            updates = {c.name: stmt.excluded[c.name] for c in table.columns
                       if c.name not in key_columns and c.name in rows[0]}
            conn.execute(stmt.on_conflict_do_update(index_elements=key_columns, set_=updates))
    return len(rows)


def _python_value(value):
    """numpy / pandas types -> plain Python (database drivers do not understand numpy)."""
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, float) and value != value:  # NaN
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, np.generic):
        return value.item()
    return value


def _to_records(df: pd.DataFrame, city_ids: dict[str, int], columns: list[str]) -> list[dict]:
    out = df.copy()
    out["city_id"] = out["city"].map(city_ids)
    out = out[columns].astype(object).where(out[columns].notna(), None)
    return [{k: _python_value(v) for k, v in row.items()} for row in out.to_dict("records")]


def _upsert_cities(engine: Engine, cities: list[config.City]) -> dict[str, int]:
    rows = [{"city_name": c.name, "country": c.country, "latitude": c.latitude, "longitude": c.longitude}
            for c in cities]
    upsert(engine, dim_city, rows, ["city_name"])
    with engine.connect() as conn:
        return {name: cid for cid, name in conn.execute(select(dim_city.c.city_id, dim_city.c.city_name))}


def _count(engine: Engine, table: Table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


def load_all(engine: Engine, hourly: pd.DataFrame, current: pd.DataFrame,
             cities: list[config.City]) -> dict[str, dict[str, int]]:
    """Load both tables. Returns {table: {"rows_sent": n, "new_rows": m}}."""
    init_db(engine)
    city_ids = _upsert_cities(engine, cities)
    columns = [c.name for c in weather_hourly.columns]
    result = {}
    for table, df in ((weather_hourly, hourly), (weather_current, current)):
        before = _count(engine, table)
        sent = upsert(engine, table, _to_records(df, city_ids, columns), KEY)
        after = _count(engine, table)
        result[table.name] = {"rows_sent": sent, "new_rows": after - before}
        log.info("%s: %d row(s) sent, %d new, %d total", table.name, sent, after - before, after)
    return result
