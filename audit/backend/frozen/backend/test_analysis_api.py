import json
import sqlite3
import unittest

from backend.analysis_api import observed_state, timeline_query
from research.session_index import ROOT, iso_utc, utc_us


class AnalysisContracts(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript((ROOT / "session_index.sql").read_text())

    def add_sample(self, endpoint, time_us, payload, driver=44):
        self.db.execute("INSERT INTO samples VALUES (?,?,?,?)",
                        (endpoint, driver, time_us, json.dumps(payload)))

    def test_timestamp_offset_and_precision(self):
        epoch = utc_us("1970-01-01T05:30:00.000017+05:30")
        self.assertEqual(epoch, 17)
        self.assertEqual(iso_utc(epoch), "1970-01-01T00:00:00.000017+00:00")
        with self.assertRaises(ValueError):
            utc_us("2024-05-26T13:00:00")

    def test_state_refuses_future_and_stale_samples(self):
        self.add_sample("car_data", 1_000_000, {"speed": 120})
        self.add_sample("car_data", 2_000_000, {"speed": 200})
        self.assertEqual(observed_state(self.db, 44, 1_100_000)["state"]["car_data"]["age_ms"], 100)
        self.assertIsNone(observed_state(self.db, 44, 1_800_000)["state"]["car_data"])

    def test_overlapping_stints_abstain(self):
        self.add_sample("laps", 1_000_000, {"lap_number": 4, "lap_duration": 80})
        self.add_sample("stints", None, {"lap_start": 1, "lap_end": 4, "compound": "HARD"})
        self.add_sample("stints", None, {"lap_start": 4, "lap_end": 10, "compound": "MEDIUM"})
        state = observed_state(self.db, 44, 2_000_000)["state"]
        self.assertEqual(state["lap"]["lap_number"], 4)
        self.assertIsNone(state["tyres"])

    def test_pagination_and_exclusive_window_end(self):
        for t in (10, 20, 30):
            self.add_sample("car_data", t, {"speed": t})
        self.add_sample("car_data", 15, {"speed": 99}, driver=1)
        first = timeline_query(self.db, "car_data", 44, 10, 30, 1, 0)
        second = timeline_query(self.db, "car_data", 44, 10, 30, 1, first["next_offset"])
        self.assertEqual(first["samples"][0]["observation"]["speed"], 10)
        self.assertEqual(second["samples"][0]["observation"]["speed"], 20)
        self.assertIsNone(second["next_offset"])
