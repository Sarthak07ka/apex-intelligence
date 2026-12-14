from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.manifest import AcquisitionTracker, FailureClass, classify_exception
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


def test_sqlite_manifest_and_failure_classification(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    tracker = AcquisitionTracker(sqlite, worker_id="test-worker")

    assert classify_exception(RuntimeError("404 Not Found")) == FailureClass.PERMANENT_UNAVAILABLE
    assert classify_exception(RuntimeError("429 Too Many Requests")) == FailureClass.RATE_LIMIT
    assert classify_exception(RuntimeError("401 Unauthorized")) == FailureClass.AUTH_REQUIRED
    assert classify_exception(RuntimeError("Connection reset")) == FailureClass.TRANSIENT

    tk = "openf1:2024:12:R:laps"
    att = tracker.mark_running(tk, "openf1", 2024, 12, "R", "laps")
    assert att == 1
    assert not tracker.is_completed(tk)

    tracker.mark_completed(tk, "openf1", 2024, 12, "R", "laps", att, 1100, checksum="abc")
    assert tracker.is_completed(tk)

    tracker.heartbeat("IDLE", None, {"ok": True})
    workers = sqlite.list_workers()
    assert len(workers) == 1
    assert workers[0]["metrics"]["ok"] is True


def test_duckdb_and_parquet_roundtrip(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "analytical.duckdb", tmp_path / "parquet")
    df = pd.DataFrame(
        [
            {
                "season": 2024,
                "round_number": 12,
                "race_name": "British Grand Prix",
                "official_name": "British GP",
                "circuit_id": "silverstone",
                "circuit_name": "Silverstone Circuit",
                "country": "UK",
                "locality": "Silverstone",
                "race_date": "2024-07-07",
                "status": "COMPLETED",
                "total_laps": 52,
                "format": "conventional",
                "source": "test",
            }
        ]
    )
    n = duck.upsert_df("races", df)
    assert n == 1
    rows = duck.query("SELECT * FROM races WHERE season=2024 AND round_number=12")
    assert len(rows) == 1
    assert rows[0]["circuit_id"] == "silverstone"

    tel = pd.DataFrame(
        {
            "season": [2024, 2024],
            "round_number": [12, 12],
            "session_code": ["R", "R"],
            "driver_code": ["VER", "VER"],
            "driver_number": [1, 1],
            "lap_number": [10, 10],
            "session_time_s": [100.0, 100.5],
            "distance_m": [500.0, 540.0],
            "speed_kmh": [288.0, 290.0],
            "throttle_pct": [100.0, 100.0],
            "brake": [False, False],
            "gear": [7, 8],
            "x": [10.0, 20.0],
            "y": [10.0, 20.0],
            "provenance_source": ["car_pos", "car_pos"],
        }
    )
    duck.write_telemetry_parquet(2024, 12, "R", tel)
    q = duck.query_telemetry_parquet(2024, 12, "R", sql_where="speed_kmh > ?", params=[289.0])
    assert len(q) == 1
    assert float(q.iloc[0]["speed_kmh"]) == 290.0
