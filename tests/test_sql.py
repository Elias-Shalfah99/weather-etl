"""Runs sql/queries.sql against a real SQLite database filled with transformed fake data.
Uses only the standard library, so it works without SQLAlchemy."""
import re
import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path

import config
from src.transform import transform_all
from tests.fakes import fake_payload

NOW = datetime(2026, 12, 26, 12, 30, tzinfo=timezone.utc)
SCHEMA = """
CREATE TABLE dim_city (city_id INTEGER PRIMARY KEY, city_name TEXT UNIQUE NOT NULL, country TEXT, latitude REAL, longitude REAL);
CREATE TABLE {t} (city_id INTEGER NOT NULL REFERENCES dim_city(city_id), observed_at TIMESTAMP NOT NULL,
  temperature_c REAL NOT NULL, temperature_f REAL NOT NULL, humidity_pct REAL, wind_speed_kmh REAL, precipitation_mm REAL,
  weather_code INTEGER, weather_description TEXT, weather_category TEXT, is_forecast BOOLEAN NOT NULL, ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (city_id, observed_at));
"""


class SqlTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA.format(t="weather_hourly") + SCHEMA.split(";\n", 1)[1].format(t="weather_current"))
        payloads = {"Latakia": fake_payload(20), "London": fake_payload(8)}
        hourly, current = transform_all(payloads, ingested_at=NOW)
        for i, name in enumerate(payloads, 1):
            self.db.execute("INSERT INTO dim_city VALUES (?,?,?,?,?)", (i, name, "x", 0, 0))
        ids = {"Latakia": 1, "London": 2}
        for table, df in (("weather_hourly", hourly), ("weather_current", current)):
            for r in df.itertuples():
                self.db.execute(f"INSERT INTO {table} VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                    ids[r.city], str(r.observed_at), r.temperature_c, r.temperature_f, r.humidity_pct,
                    r.wind_speed_kmh, r.precipitation_mm, int(r.weather_code), r.weather_description,
                    r.weather_category, int(r.is_forecast), str(r.ingested_at)))

    def test_every_query_runs(self):
        text = (Path(config.BASE_DIR) / "sql" / "queries.sql").read_text(encoding="utf-8")
        text = re.sub(r"--[^\n]*", "", text)
        queries = [q.strip() for q in text.split(";") if q.strip()]
        self.assertGreaterEqual(len(queries), 8)
        for q in queries:
            rows = self.db.execute(q).fetchall()
            if "HAVING COUNT(*) > 1" in q:
                self.assertEqual(rows, [])       # data quality query: no duplicates
            else:
                self.assertTrue(rows, q[:60])

    def test_upsert_keeps_one_row_per_key(self):
        self.db.execute("""INSERT INTO weather_hourly SELECT * FROM weather_hourly LIMIT 1
                           ON CONFLICT (city_id, observed_at) DO UPDATE SET temperature_c = 99""")
        n = self.db.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0]
        self.assertEqual(n, 96)  # 2 cities x 48 hours, still no duplicates


if __name__ == "__main__":
    unittest.main()
