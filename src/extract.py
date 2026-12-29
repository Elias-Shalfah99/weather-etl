"""EXTRACT: download raw weather JSON from the Open-Meteo API.

Reliability features: a shared HTTP session, automatic retries with exponential
backoff for temporary errors (429 / 5xx), a timeout on every request, and
one city failing never stops the other cities.
"""
from __future__ import annotations

import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import config

log = logging.getLogger(__name__)


class ExtractError(Exception):
    """The API could not give us usable data."""


def build_session() -> requests.Session:
    retry = Retry(
        total=config.MAX_RETRIES,
        backoff_factor=config.BACKOFF_SECONDS,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "weather-etl/1.0 (learning project)"})
    return session


def fetch_city(session: requests.Session, city: config.City) -> dict:
    """Return the raw JSON payload for one city (current + hourly, in UTC)."""
    params = {
        "latitude": city.latitude,
        "longitude": city.longitude,
        "current": config.WEATHER_VARIABLES,
        "hourly": config.WEATHER_VARIABLES,
        "timezone": "UTC",  # all timestamps come back in UTC
        "past_days": config.PAST_DAYS,
        "forecast_days": config.FORECAST_DAYS,
    }
    try:
        response = session.get(config.API_URL, params=params, timeout=config.REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:  # ValueError = invalid JSON
        raise ExtractError(f"{city.name}: request failed ({exc})") from exc

    if not isinstance(payload, dict) or payload.get("error"):
        reason = payload.get("reason") if isinstance(payload, dict) else "unexpected response"
        raise ExtractError(f"{city.name}: API returned an error ({reason})")
    for key in ("current", "hourly"):
        if key not in payload:
            raise ExtractError(f"{city.name}: response has no '{key}' section")
    return payload


def extract_all(
    cities: list[config.City], session: requests.Session | None = None
) -> tuple[dict[str, dict], list[str]]:
    """Fetch every city. Returns (payloads by city name, names of failed cities)."""
    session = session or build_session()
    payloads: dict[str, dict] = {}
    failed: list[str] = []
    for city in cities:
        try:
            payloads[city.name] = fetch_city(session, city)
            log.info("Extracted %s (%d hourly rows)", city.name, len(payloads[city.name]["hourly"].get("time", [])))
        except ExtractError as exc:
            log.error("%s", exc)
            failed.append(city.name)
    if not payloads:
        raise ExtractError("No city could be extracted - check your internet connection")
    return payloads, failed
