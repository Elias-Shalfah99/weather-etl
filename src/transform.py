"""TRANSFORM: raw JSON -> clean, validated pandas DataFrames.

Steps: structure -> types -> UTC time -> remove impossible values ->
drop unusable rows -> derived columns -> remove duplicates  -> validate.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.weather_codes import describe

log = logging.getLogger(__name__)


class TransformError(Exception):
    """Data is not in the shape we expect."""


# Open-Meteo name -> our column name
RENAME = {
    "time": "observed_at",
    "temperature_2m": "temperature_c",
    "relative_humidity_2m": "humidity_pct",
    "wind_speed_10m": "wind_speed_kmh",
    "precipitation": "precipitation_mm",
    "weather_code": "weather_code",
}
NUMERIC = ["temperature_c", "humidity_pct", "wind_speed_kmh", "precipitation_mm"]
# Values outside these ranges are physically impossible -> treated as missing.
RANGES = {
    "temperature_c": (-90, 60),
    "humidity_pct": (0, 100),
    "wind_speed_kmh": (0, 500),
    "precipitation_mm": (0, 1000),
}
FINAL_COLUMNS = [
    "city", "observed_at", "temperature_c", "temperature_f", "humidity_pct",
    "wind_speed_kmh", "precipitation_mm", "weather_code", "weather_description",
    "weather_category", "is_forecast", "ingested_at",
]


def _raw_frame(city: str, payload: dict, kind: str) -> pd.DataFrame:
    try:
        if kind == "hourly":
            df = pd.DataFrame(payload["hourly"])  # fails if column lengths differ
        else:
            current = {k: v for k, v in payload["current"].items() if k != "interval"}
            df = pd.DataFrame([current])
        df = df.rename(columns=RENAME)
    except (KeyError, ValueError, TypeError) as exc:
        raise TransformError(f"{city}: cannot read '{kind}' section ({exc})") from exc
    missing = {"observed_at", "temperature_c"} - set(df.columns)
    if missing:
        raise TransformError(f"{city}: '{kind}' section lacks {sorted(missing)}")
    for col in NUMERIC + ["weather_code"]:
        if col not in df.columns:
            df[col] = np.nan
    df.insert(0, "city", city)
    return df


def clean(df: pd.DataFrame, ingested_at: datetime) -> pd.DataFrame:
    df = df.copy()

    # 1) Types + standard UTC time (strings from the API have no timezone -> we asked for UTC)
    df["observed_at"] = pd.to_datetime(df["observed_at"], utc=True, errors="coerce")
    for col in NUMERIC:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")  # ints from the API -> float
    df["weather_code"] = pd.to_numeric(df["weather_code"], errors="coerce")

    # 2) Impossible values -> missing (NaN), and we count them in the log
    for col, (low, high) in RANGES.items():
        bad = df[col].notna() & ~df[col].between(low, high)
        if bad.any():
            log.warning("%s: %d value(s) outside %s..%s set to null", col, int(bad.sum()), low, high)
            df.loc[bad, col] = np.nan

    # 3) Rows we cannot use at all: no timestamp or no temperature
    unusable = df["observed_at"].isna() | df["temperature_c"].isna()
    if unusable.any():
        log.warning("Dropping %d row(s) without timestamp/temperature", int(unusable.sum()))
        df = df[~unusable]

    # 4) Derived columns
    ts = pd.Timestamp(ingested_at)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    df["temperature_f"] = (df["temperature_c"] * 9 / 5 + 32).round(1)
    df["weather_code"] = df["weather_code"].round().astype("Int64")
    described = df["weather_code"].map(describe)
    df["weather_description"] = described.map(lambda t: t[0])
    df["weather_category"] = described.map(lambda t: t[1])
    df["ingested_at"] = ts
    df["is_forecast"] = df["observed_at"] > ts  # hours in the future are forecasts

    # 5) Duplicates: keep the last one per (city, time)
    before = len(df)
    df = df.drop_duplicates(subset=["city", "observed_at"], keep="last")
    if len(df) != before:
        log.warning("Removed %d duplicate row(s)", before - len(df))

    return df[FINAL_COLUMNS].reset_index(drop=True)


def validate(df: pd.DataFrame) -> None:
    """Final safety net before loading. Raises TransformError if anything is off."""
    if list(df.columns) != FINAL_COLUMNS:
        raise TransformError(f"Unexpected columns: {list(df.columns)}")
    if df.empty:
        return
    if df["observed_at"].isna().any() or df["temperature_c"].isna().any():
        raise TransformError("Null in a required column")
    if df.duplicated(subset=["city", "observed_at"]).any():
        raise TransformError("Duplicate (city, observed_at) rows")
    if not pd.api.types.is_datetime64_any_dtype(df["observed_at"]) or str(df["observed_at"].dt.tz) != "UTC":
        raise TransformError("observed_at must be a UTC datetime")
    for col in NUMERIC + ["temperature_f"]:
        if not pd.api.types.is_float_dtype(df[col]):
            raise TransformError(f"{col} must be float, got {df[col].dtype}")


def transform_all(
    payloads: dict[str, dict], ingested_at: datetime | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (hourly_df, current_df) for all cities. A bad city is skipped, not fatal."""
    ingested_at = ingested_at or datetime.now(timezone.utc)
    hourly_parts, current_parts = [], []
    for city, payload in payloads.items():
        try:
            h = clean(_raw_frame(city, payload, "hourly"), ingested_at)
            c = clean(_raw_frame(city, payload, "current"), ingested_at)
            hourly_parts.append(h)
            current_parts.append(c)
        except TransformError as exc:
            log.error("%s", exc)
    if not hourly_parts:
        raise TransformError("Nothing could be transformed")
    hourly = pd.concat(hourly_parts, ignore_index=True)
    current = pd.concat(current_parts, ignore_index=True)
    validate(hourly)
    validate(current)
    log.info("Transformed %d hourly row(s) and %d current row(s)", len(hourly), len(current))
    return hourly, current
