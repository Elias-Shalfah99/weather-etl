import copy
import unittest
from datetime import datetime, timezone

import pandas as pd

from src.transform import FINAL_COLUMNS, TransformError, transform_all, validate
from tests.fakes import fake_payload

NOW = datetime(2026, 12, 26, 12, 30, tzinfo=timezone.utc)


class TransformTests(unittest.TestCase):
    def run_t(self, payload, city="Latakia"):
        return transform_all({city: payload}, ingested_at=NOW)

    def test_shape_types_and_utc(self):
        hourly, current = self.run_t(fake_payload())
        self.assertEqual(list(hourly.columns), FINAL_COLUMNS)
        self.assertEqual(len(hourly), 48)
        self.assertEqual(len(current), 1)
        self.assertEqual(str(hourly["observed_at"].dt.tz), "UTC")

    def test_fahrenheit_category_forecast_flag(self):
        hourly, _ = self.run_t(fake_payload(base_temp=0.0))
        row = hourly.iloc[0]
        self.assertEqual(row["temperature_f"], 32.0)
        self.assertEqual(row["weather_category"], "Rain")   # code 61 at index 0
        self.assertEqual(hourly.loc[hourly["weather_code"] == 3, "weather_category"].iloc[0], "Cloudy")
        self.assertFalse(hourly.iloc[0]["is_forecast"])      # 2026-12-25 is in the past
        self.assertTrue(hourly.iloc[-1]["is_forecast"])      # 2026-12-26 23:00 is after NOW

    def test_nulls_and_impossible_values(self):
        p = fake_payload(hours=4)
        p["hourly"]["temperature_2m"][0] = None            # unusable row -> dropped
        p["hourly"]["relative_humidity_2m"][1] = 250       # impossible -> null
        p["hourly"]["wind_speed_10m"][2] = None            # kept, stays null
        p["hourly"]["weather_code"][3] = None              # kept, "Unknown"
        hourly, _ = self.run_t(p)
        self.assertEqual(len(hourly), 3)
        self.assertTrue(pd.isna(hourly["humidity_pct"].iloc[0]))
        self.assertTrue(pd.isna(hourly["wind_speed_kmh"].iloc[1]))
        self.assertEqual(hourly["weather_category"].iloc[2], "Unknown")

    def test_duplicates_removed(self):
        p = fake_payload(hours=3)
        for k in p["hourly"]:
            p["hourly"][k] = p["hourly"][k] + p["hourly"][k][:1]   # repeat first hour
        hourly, _ = self.run_t(p)
        self.assertEqual(len(hourly), 3)

    def test_bad_city_is_skipped_not_fatal(self):
        bad = fake_payload(); bad["hourly"]["temperature_2m"] = [1, 2]   # lengths differ
        hourly, _ = transform_all({"Bad": bad, "Good": fake_payload()}, ingested_at=NOW)
        self.assertEqual(set(hourly["city"]), {"Good"})

    def test_everything_bad_raises(self):
        with self.assertRaises(TransformError):
            transform_all({"Bad": {"hourly": {}, "current": {}}}, ingested_at=NOW)

    def test_validate_catches_duplicates(self):
        hourly, _ = self.run_t(fake_payload(hours=3))
        with self.assertRaises(TransformError):
            validate(pd.concat([hourly, hourly.iloc[:1]], ignore_index=True))

    def test_input_not_mutated(self):
        p = fake_payload(); before = copy.deepcopy(p); self.run_t(p)
        self.assertEqual(p, before)


if __name__ == "__main__":
    unittest.main()
