"""Tests the real load layer (needs SQLAlchemy; skipped automatically if it is missing)."""
import unittest
from datetime import datetime, timezone

try:
    import sqlalchemy  # noqa: F401
    HAVE_SA = True
except ImportError:
    HAVE_SA = False

import config
from src.transform import transform_all
from tests.fakes import fake_payload

NOW = datetime(2026, 12, 26, 12, 30, tzinfo=timezone.utc)


@unittest.skipUnless(HAVE_SA, "SQLAlchemy not installed")
class LoadTests(unittest.TestCase):
    def setUp(self):
        from src.load import get_engine
        self.engine = get_engine("sqlite:///:memory:")
        self.cities = config.CITIES[:2]
        payloads = {c.name: fake_payload(10 + i) for i, c in enumerate(self.cities)}
        self.hourly, self.current = transform_all(payloads, ingested_at=NOW)

    def counts(self):
        from sqlalchemy import func, select
        from src.load import weather_current, weather_hourly
        with self.engine.connect() as c:
            return [c.execute(select(func.count()).select_from(t)).scalar_one() for t in (weather_hourly, weather_current)]

    def test_idempotent(self):
        from src.load import load_all
        first = load_all(self.engine, self.hourly, self.current, self.cities)
        self.assertEqual(first["weather_hourly"]["new_rows"], 96)
        second = load_all(self.engine, self.hourly, self.current, self.cities)
        self.assertEqual(second["weather_hourly"]["new_rows"], 0)
        self.assertEqual(self.counts(), [96, 2])

    def test_update_on_conflict(self):
        from sqlalchemy import select
        from src.load import load_all, weather_hourly
        load_all(self.engine, self.hourly, self.current, self.cities)
        changed = self.hourly.copy(); changed["temperature_c"] += 5; changed["temperature_f"] += 9
        load_all(self.engine, changed, self.current, self.cities)
        with self.engine.connect() as c:
            temp = c.execute(select(weather_hourly.c.temperature_c).order_by(weather_hourly.c.observed_at).limit(1)).scalar_one()
        self.assertAlmostEqual(temp, self.hourly["temperature_c"].iloc[0] + 5)
        self.assertEqual(self.counts()[0], 96)


if __name__ == "__main__":
    unittest.main()
