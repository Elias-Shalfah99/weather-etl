import unittest
from unittest.mock import MagicMock

import requests

import config
from src.extract import ExtractError, extract_all, fetch_city
from tests.fakes import fake_payload

CITY = config.CITIES[0]


def session_returning(payload=None, error=None, status=200):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload
    resp.raise_for_status.side_effect = None if status < 400 else requests.HTTPError("boom")
    session = MagicMock()
    session.get.side_effect = error if error else None
    session.get.return_value = resp
    return session


class ExtractTests(unittest.TestCase):
    def test_ok_and_timeout_used(self):
        s = session_returning(fake_payload())
        self.assertIn("hourly", fetch_city(s, CITY))
        self.assertEqual(s.get.call_args.kwargs["timeout"], config.REQUEST_TIMEOUT)
        self.assertEqual(s.get.call_args.kwargs["params"]["timezone"], "UTC")

    def test_http_error(self):
        with self.assertRaises(ExtractError):
            fetch_city(session_returning({}, status=500), CITY)

    def test_network_error(self):
        with self.assertRaises(ExtractError):
            fetch_city(session_returning(error=requests.ConnectionError("down")), CITY)

    def test_api_error_json(self):
        with self.assertRaises(ExtractError):
            fetch_city(session_returning({"error": True, "reason": "bad"}), CITY)

    def test_missing_section(self):
        with self.assertRaises(ExtractError):
            fetch_city(session_returning({"hourly": {}}), CITY)

    def test_one_city_failing_does_not_stop_others(self):
        good, bad = config.CITIES[0], config.CITIES[1]
        s = MagicMock()
        ok = MagicMock(); ok.json.return_value = fake_payload(); ok.raise_for_status.return_value = None
        s.get.side_effect = [ok, requests.Timeout("slow")]
        payloads, failed = extract_all([good, bad], s)
        self.assertEqual(list(payloads), [good.name])
        self.assertEqual(failed, [bad.name])

    def test_all_failing_raises(self):
        s = MagicMock(); s.get.side_effect = requests.ConnectionError("down")
        with self.assertRaises(ExtractError):
            extract_all(config.CITIES[:2], s)


if __name__ == "__main__":
    unittest.main()
