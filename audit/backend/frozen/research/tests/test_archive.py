import json
import sqlite3
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from archive import acquire, match_session, report_worker
from archive_quality import failure_kind, inspect_partition, summarize_stream, timestamp


class ArchiveTests(unittest.TestCase):
    def test_rejects_ambiguous_session_mapping(self):
        race = {"date": "2024-05-26"}
        session = {"session_name": "Race", "date_start": "2024-05-26T13:00:00+00:00",
                   "date_end": "2024-05-26T15:00:00+00:00"}
        self.assertEqual(match_session(race, [session]), session)
        self.assertIsNone(match_session(race, [session, session.copy()]))
        self.assertIsNone(match_session(race, [dict(session, session_name="Sprint")]))

    def test_identity_validation_and_checkpoint_reuse(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("""CREATE TABLE partitions (
            season, round, session, endpoint, driver, status, rows, error, provenance, updated,
            PRIMARY KEY (season,round,session,endpoint,driver)
        )""")
        args = (db, 2024, 8, 9523, "car_data", 44)
        with patch("archive.fetch", return_value=[{"session_key": 9523, "driver_number": 1}]):
            self.assertIsNone(acquire(*args))
        with patch("archive.fetch", return_value=[{"session_key": 9523, "driver_number": 44}]) as source:
            self.assertEqual(acquire(*args), 1)
        with patch("archive.cache_path") as path, patch("archive.fetch") as source:
            path.return_value.is_file.return_value = True
            self.assertEqual(acquire(*args), 1)
            source.assert_not_called()
        with patch("archive.cache_path") as path, patch("archive.fetch") as source:
            path.return_value.is_file.return_value = False
            source.side_effect = HTTPError("https://example.invalid/", 429, "Too Many Requests", None, None)
            self.assertIsNone(acquire(*args))
        self.assertEqual(db.execute("SELECT status, rows FROM partitions").fetchone(), ("failed", None))

    def test_venue_country_and_cancellation(self):
        race = {"date": "2024-05-26", "Circuit": {"circuitId": "monaco", "Location": {"country": "Monaco"}}}
        event = {"session_name": "Race", "date_start": "2024-05-26T13:00:00+00:00",
                 "date_end": "2024-05-26T16:00:00+00:00", "country_name": "Monaco", "circuit_key": 22}
        self.assertEqual(match_session(race, [event]), event)
        for change in ({"circuit_key": 23}, {"country_name": "France"}, {"is_cancelled": True}):
            self.assertIsNone(match_session(race, [{**event, **change}]))

    def test_late_start_uses_venue_local_date(self):
        race = {"date": "2024-11-23", "Circuit": {"Location": {"country": "USA"}}}
        session = {"session_name": "Race", "session_key": 9644, "country_name": "United States",
                   "date_start": "2024-11-24T06:00:00Z", "date_end": "2024-11-24T08:00:00Z",
                   "gmt_offset": "-08:00:00"}
        self.assertEqual(match_session(race, [session]), session)

    def test_sepang_country_override_is_tied_to_session_venue_and_date(self):
        race = {"date": "2026-10-04", "Circuit": {"Location": {"country": "Malaysia"}}}
        session = {"session_name": "Race", "session_key": 11731, "circuit_key": 12,
                   "country_name": "Bahrain", "date_start": "2026-10-04T07:00:00Z",
                   "date_end": "2026-10-04T09:00:00Z"}
        self.assertEqual(match_session(race, [session]), session)
        self.assertIsNone(match_session(race, [dict(session, circuit_key=63)]))

    def test_contiguous_coverage_excludes_outage_and_denominates_by_window(self):
        rows = [{"date": f"2024-05-26T13:00:{x:02d}Z"} for x in (0, 1, 2, 20, 21)]
        start, end = timestamp(rows[0]["date"]), timestamp("2024-05-26T13:00:30+00:00")
        quality = summarize_stream(rows, "car_data", start, end)
        self.assertEqual(quality["long_gap_count"], 1)
        self.assertAlmostEqual(quality["within_window_contiguous_fraction"], 0.1)
        self.assertIsNone(summarize_stream(rows, "position", start, end)["within_window_contiguous_fraction"])

    def test_reconciliation_rejects_incomplete_cache(self):
        with TemporaryDirectory() as tmp, patch("archive_quality.CACHE", Path(tmp)):
            from archive_quality import cache_path, partition_query
            row = dict(endpoint="car_data", session=9523, driver=44, status="ready", rows=2)
            self.assertEqual(inspect_partition(row)["source_state"], "missing_cache")
            path = cache_path("car_data", partition_query(9523, 44))
            path.write_text(json.dumps([dict(session_key=9523, driver_number=44)]))
            self.assertEqual(inspect_partition(row)["source_state"], "invalid_cache")

    def test_failures_distinguish_rate_limit_and_availability(self):
        self.assertEqual(failure_kind("HTTP Error 429: Too Many Requests"), "rate_limit")
        self.assertEqual(failure_kind("HTTP Error 404: Not Found"), "endpoint_or_data_unavailable")
        self.assertEqual(failure_kind("HTTP Error 403: Forbidden"), "authentication_or_authorization")

    def test_worker_records_actual_lifecycle(self):
        args = SimpleNamespace(season=[2024], round=[8], streams=True)
        with TemporaryDirectory() as tmp:
            store = Path(tmp)
            state = store / "archive-worker.json"
            with report_worker(store, args):
                self.assertEqual(json.loads(state.read_text())["status"], "running")
            self.assertEqual(json.loads(state.read_text())["status"], "completed")
            with self.assertRaises(RuntimeError), report_worker(store, args):
                raise RuntimeError("interrupted")
            self.assertEqual(json.loads(state.read_text())["status"], "interrupted")

    def test_unavailable_partition_waits_for_explicit_recheck(self):
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            db.execute("""CREATE TABLE partitions (
                season,round,session,endpoint,driver,status,rows,error,provenance,updated,
                PRIMARY KEY(season,round,session,endpoint,driver)
            )""")
            db.execute("INSERT INTO partitions VALUES (2024,8,9523,'starting_grid',0,'failed',NULL,?,NULL,NULL)",
                       ("HTTP Error 404: Not Found",))
            args = (db,2024,8,9523,"starting_grid")
            with patch("archive.fetch", return_value=[{"session_key":9523}]) as source:
                self.assertIsNone(acquire(*args))
                source.assert_not_called()
                self.assertEqual(acquire(*args,retry_unavailable=True),1)
