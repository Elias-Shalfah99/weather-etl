"""Fake Open-Meteo responses, so tests run offline."""
from datetime import datetime, timedelta, timezone


def fake_payload(base_temp=20.0, hours=48, start=None):
    start = start or datetime(2026, 12, 25, 0, tzinfo=timezone.utc)
    times = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(hours)]
    n = len(times)
    return {
        "current": {"time": "2026-12-26T12:15", "interval": 900, "temperature_2m": base_temp,
                    "relative_humidity_2m": 55, "wind_speed_10m": 12.5, "precipitation": 0.0, "weather_code": 3},
        "hourly": {
            "time": times,
            "temperature_2m": [base_temp + (i % 24) / 4 for i in range(n)],
            "relative_humidity_2m": [50 + i % 30 for i in range(n)],
            "wind_speed_10m": [5 + i % 20 for i in range(n)],
            "precipitation": [0.5 if i % 10 == 0 else 0.0 for i in range(n)],
            "weather_code": [61 if i % 10 == 0 else 3 for i in range(n)],
        },
    }
