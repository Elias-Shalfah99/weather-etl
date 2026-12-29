"""Central configuration. Everything that may change lives here (or in .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv is optional: without it we just read real environment variables
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

# Absolute paths, so the pipeline works no matter where cron / Task Scheduler starts it.
BASE_DIR = Path(__file__).resolve().parent
if load_dotenv:
    load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class City:
    name: str
    country: str
    latitude: float
    longitude: float


# Add or remove cities here. (Coordinates: https://open-meteo.com/en/docs/geocoding-api)
CITIES: list[City] = [
    City("Latakia", "Syria", 35.52, 35.79),
    City("Damascus", "Syria", 33.51, 36.29),
    City("London", "United Kingdom", 51.51, -0.13),
    City("Tokyo", "Japan", 35.68, 139.69),
    City("New York", "United States", 40.71, -74.01),
]

# --- API ---------------------------------------------------------------------
API_URL = "https://api.open-meteo.com/v1/forecast"
# Same variables for "current" and "hourly" (names are Open-Meteo's).
WEATHER_VARIABLES = "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,weather_code"
PAST_DAYS = int(os.getenv("PAST_DAYS", "1"))
FORECAST_DAYS = int(os.getenv("FORECAST_DAYS", "1"))

REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "15"))  # seconds, per request
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "4"))
BACKOFF_SECONDS = float(os.getenv("BACKOFF_SECONDS", "1.5"))  # waits 1.5s, 3s, 6s, ...

# --- Database ----------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'weather.db').as_posix()}")

# --- Logging -----------------------------------------------------------------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_DIR = BASE_DIR / "logs"
