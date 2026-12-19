"""Synthetic regression cases for OpenF1 lap attribution and gap preservation."""
from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline, _assign_recorded_laps
from apex.db.duck_store import DuckStore


def test_assigns_only_evidence_bounded_lap_windows():
    laps = pd.DataFrame(
        [(1, 100, 90000), (2, 193, None), (3, 282, 90000), (5, 600, None), (7, 790, 80000)],
        columns=["lap_number", "lap_start_time_s", "lap_time_ms"],
    )
    times = np.array([-100, 99.999, 100, 189.999, 190, 192, 193, 281, 282, 371, 372, 599, 600, 760, 790, 869, 870, np.nan])
    actual = _assign_recorded_laps(times, laps)
    expected = pd.array([None, None, 1, 1, None, None, 2, 2, 3, 3, None, None, None, None, 7, 7, None, None], dtype="Int32")
    pd.testing.assert_extension_array_equal(actual, expected)


def test_conflicting_starts_prevent_lap_assignment_and_missing_metadata_stays_missing():
    times = np.array([9.5, 10.0, 10.5, 11.0, 11.5, 50.5])
    laps = pd.DataFrame(
        [(1, 9, 2000), (2, 10, 2000), (3, 10, 2000), (4, 11, 2000), (4, 50, 2000)],
        columns=["lap_number", "lap_start_time_s", "lap_time_ms"],
    )
    pd.testing.assert_extension_array_equal(
        _assign_recorded_laps(times, laps), pd.array([1, None, None, None, None, None], dtype="Int32")
    )
    assert _assign_recorded_laps(times, pd.DataFrame()).isna().all()


def test_acquisition_preserves_unassigned_telemetry_in_parquet(tmp_path):
    origin = pd.Timestamp("2025-03-01T14:00:00Z")

    class FakeOpenF1:
        def fetch_car_data(self, session_key, driver_number):
            return [
                {"date": (origin + pd.Timedelta(seconds=t)).isoformat(), "speed": 200,
                 "throttle": 90, "n_gear": 5, "drs": 0, "rpm": 10000, "brake": 0}
                for t in (-5, 0, 1, 2, 3, 4)
            ]

        def fetch_location(self, session_key, driver_number):
            return []

    pipeline = object.__new__(OpenF1HistoricalPipeline)
    pipeline.openf1 = FakeOpenF1()
    laps = pd.DataFrame([{"driver_number": 1, "lap_number": 7, "lap_start_time_s": 1.0, "lap_time_ms": 2000.0}])
    rows = pipeline._acquire_session_telemetry(
        1234, 2025, 1, origin,
        {1: {"code": "AAA", "constructor_id": "a"}, 2: {"code": "BBB", "constructor_id": "b"}},
        laps,
    )
    assert len(rows) == 12
    duck = DuckStore(tmp_path / "temporary.duckdb", tmp_path / "parquet")
    result = duck.write_telemetry_parquet(2025, 1, "R", rows)
    with duckdb.connect() as reader:
        recovered = reader.execute("""
            SELECT driver_code, session_time_s, lap_number FROM read_parquet(?, hive_partitioning=false)
            WHERE lap_number IS NOT NULL ORDER BY driver_code, session_time_s
            """, [str(result)]).fetchall()
        total = reader.execute("SELECT count(*) FROM read_parquet(?)", [str(result)]).fetchone()[0]
    assert total == 12
    assert recovered == [("AAA", 1.0, 7), ("AAA", 2.0, 7)]


def test_empty_telemetry_does_not_mark_full_task_complete_and_stale_completion_is_retryable(tmp_path):
    from types import SimpleNamespace

    from apex.acquisition.manifest import AcquisitionTracker
    from apex.db.sqlite_store import SQLiteStore

    sqlite = SQLiteStore(tmp_path / "ops.db")
    pipeline = object.__new__(OpenF1HistoricalPipeline)
    pipeline.sqlite = sqlite
    pipeline.duck = DuckStore(tmp_path / "temporary.duckdb", tmp_path / "parquet")
    pipeline.tracker = AcquisitionTracker(sqlite)
    pipeline.openf1 = SimpleNamespace(
        fetch_drivers=lambda _: [{"driver_number": 1, "name_acronym": "AAA"}],
        fetch_laps=lambda _: [{"driver_number": 1, "lap_number": 1, "date_start": "2025-03-01T14:00:00Z",
                               "lap_duration": 89.0}],
        **dict.fromkeys(
            ["fetch_stints", "fetch_pit", "fetch_race_control", "fetch_weather", "fetch_position", "fetch_intervals"],
            lambda _: [],
        ),
    )
    item = {"season": 2025, "round_number": 1, "circuit_id": "fixture", "race_name": "Synthetic Grand Prix",
            "openf1_session_key": 100, "date_start": "2025-03-01T14:00:00Z"}
    pipeline._acquire_session_telemetry = lambda *_: pd.DataFrame()
    first = pipeline.acquire_race(item, include_telemetry=True)
    assert first["status"] == "failed"
    assert "telemetry returned no usable rows" in first["error"]
    assert pipeline.duck.query("SELECT count(*) AS rows FROM laps") == [{"rows": 1}]
    assert not pipeline.tracker.is_completed(first["task_key"])

    pipeline.tracker.mark_completed(first["task_key"], "openf1", 2025, 1, "R", "full", 1, 1)
    pipeline._acquire_session_telemetry = lambda *_: pd.DataFrame({
        "season": [2025, 2025], "round_number": [1, 1], "session_code": ["R", "R"],
        "driver_code": ["AAA", "AAA"], "lap_number": pd.array([None, 1], dtype="Int32"),
    })
    repaired = pipeline.acquire_race(item, include_telemetry=True)
    assert repaired["status"] == "completed"
    assert repaired["telemetry_rows"] == 2
    assert pipeline.duck.telemetry_path(2025, 1, "R").is_file()
    assert pipeline.acquire_race(item, include_telemetry=True)["status"] == "skipped_cached"
