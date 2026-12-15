import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from research.processing import run_cycle


class ProcessingWorkerTests(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.store = self.root / "data"
        self.store.mkdir()
        self.cache = self.root / "cache" / "openf1"
        self.cache.mkdir(parents=True)
        self.manifest = sqlite3.connect(self.store / "archive.sqlite")
        self.addCleanup(self.manifest.close)
        self.manifest.execute("""CREATE TABLE partitions (
            season, round, session, endpoint, driver, status, rows, error, provenance, updated_at
        )""")

    def add_source(self, endpoint, driver):
        url = "https://api.openf1.org/v1/" + endpoint + "?session_key=1"
        payload = json.dumps([{"session_key": 1, "driver_number": 44,
                               "date": "2024-05-26T13:01:01Z"}]).encode()
        path = self.cache / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        path.write_bytes(payload)
        proof = [{"url": url, "sha256": hashlib.sha256(payload).hexdigest()}]
        self.manifest.execute("INSERT INTO partitions VALUES (2024,8,1,?,?,'ready',1,NULL,?,?)",
                              (endpoint, driver, json.dumps(proof), "2024-05-27T00:00:00+00:00"))
        self.manifest.commit()
        return path

    def test_complete_race_published_and_unchanged_race_skipped(self):
        self.add_source("drivers", 0)
        self.add_source("car_data", 44)
        state = {}
        self.assertEqual(run_cycle(self.root, state, min_free_gib=0), 0)
        location = self.add_source("location", 44)
        self.assertEqual(run_cycle(self.root, state, min_free_gib=0), 1)
        self.assertEqual(state["2024-8"]["status"], "ready")
        target = self.store / "2024_8_analysis.sqlite"
        built_at = target.stat().st_mtime_ns
        self.assertEqual(run_cycle(self.root, state, min_free_gib=0), 0)
        self.assertEqual(target.stat().st_mtime_ns, built_at)
        # A lost source invalidates the build attempt and preserves the existing artifact.
        location.unlink()
        self.assertEqual(run_cycle(self.root, state, min_free_gib=0), 1)
        self.assertEqual(state["2024-8"]["status"], "failed")
        self.assertEqual(target.stat().st_mtime_ns, built_at)
        self.assertEqual(run_cycle(self.root, state, min_free_gib=0), 0)
