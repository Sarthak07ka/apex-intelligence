from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.codex_bridge import CodexInteroperabilityBridge
from apex.acquisition.fastf1_client import FastF1Client
from apex.acquisition.manifest import AcquisitionTracker, FailureClass, classify_exception
from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline
from apex.acquisition.pipeline import HistoricalAcquisitionPipeline
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.canonical import (
    CLASSIFIED,
    COLLISION,
    DNS,
    DSQ,
    MECHANICAL,
    NC,
    RETIRED_UNKNOWN,
    WITHDRAWN,
    format_session_datetime_utc,
    normalize_circuit_id,
    normalize_classification,
    normalize_constructor_id,
    normalize_grid_position,
    normalize_result_position,
    resolve_jolpica_driver_code,
    should_replace_bundle,
    telemetry_readiness_tier,
)
from apex.processing.pipeline import AnalyticalProcessingPipeline
from apex.processing.reliability import ReliabilityIntelligenceEngine


def test_b18_canonical_normalizers() -> None:
    assert normalize_constructor_id("Red Bull Racing") == "red_bull"
    assert normalize_constructor_id("Oracle Red Bull Racing") == "red_bull"
    assert normalize_constructor_id("red-bull") == "red_bull"
    assert normalize_constructor_id("Aston Martin Aramco") == "aston_martin"
    assert normalize_constructor_id("Visa Cash App RB") == "rb"
    assert normalize_constructor_id("Racing Bulls") == "rb"
    assert normalize_constructor_id("Kick Sauber") == "sauber"
    assert normalize_constructor_id("Stake F1 Team Kick Sauber") == "sauber"
    assert normalize_constructor_id("Alfa Romeo F1 Team Stake") == "alfa"
    assert normalize_constructor_id("Scuderia AlphaTauri") == "alphatauri"

    assert normalize_circuit_id("Bahrain International Circuit") == "bahrain"
    assert normalize_circuit_id("Autodromo Nazionale Monza") == "monza"
    assert normalize_circuit_id("spa-francorchamps") == "spa"
    assert normalize_circuit_id("lusail") == "losail"
    assert normalize_circuit_id("las-vegas") == "vegas"
    assert normalize_circuit_id("Circuit de Barcelona-Catalunya") == "catalunya"

    assert resolve_jolpica_driver_code("max_verstappen") == "VER"
    assert resolve_jolpica_driver_code("de_vries") == "DEV"
    assert resolve_jolpica_driver_code("mick_schumacher") == "MSC"
    assert resolve_jolpica_driver_code("sergio_perez") == "PER"
    assert resolve_jolpica_driver_code("kevin_magnussen") == "MAG"
    assert resolve_jolpica_driver_code("guanyu_zhou") == "ZHO"

    assert normalize_classification("Finished") == CLASSIFIED
    assert normalize_classification("+1 Lap") == CLASSIFIED
    assert normalize_classification("Engine") == MECHANICAL
    assert normalize_classification("Gearbox") == MECHANICAL
    assert normalize_classification("Collision damage") == COLLISION
    assert normalize_classification("Spun off") == COLLISION
    assert normalize_classification("Disqualified") == DSQ
    assert normalize_classification("Did not start") == DNS
    assert normalize_classification("Not classified") == NC
    assert normalize_classification("Withdrew") == WITHDRAWN
    assert normalize_classification("Retired") == RETIRED_UNKNOWN

    assert normalize_grid_position(0) is None
    assert normalize_grid_position("0") is None
    assert normalize_grid_position(5) == 5
    assert normalize_result_position(1, status="Finished") == 1
    assert normalize_result_position(20, status="Disqualified") is None
    assert normalize_result_position(19, status="Did not start") is None
    assert normalize_result_position(18, status="Withdrew", position_text="W") is None


def test_b21_m2_format_session_datetime_utc() -> None:
    assert format_session_datetime_utc("2026-03-01", "14:00:00Z") == "2026-03-01T14:00:00Z"
    assert format_session_datetime_utc("2026-03-01", "14:00") == "2026-03-01T14:00:00Z"
    assert format_session_datetime_utc("2026-03-01", "14:00:00+00:00") == "2026-03-01T14:00:00Z"
    assert format_session_datetime_utc("2026-03-01", None) == "2026-03-01"
    assert format_session_datetime_utc("2026-03-01T14:00:00Z", "14:00:00Z") == "2026-03-01T14:00:00Z"


def test_b20_h6_season_aware_get_circuit(tmp_path: Path) -> None:
    sql = SQLiteStore(tmp_path / "ops.db")
    sql.upsert_circuit(
        {
            "circuit_id": "spa",
            "layout_version": "2022.v1",
            "season_from": 2022,
            "season_to": 2022,
            "circuit_name": "Spa",
            "country": "Belgium",
            "locality": "Spa",
            "source": "stub_empty",
            "geometry": [],
            "corners": [],
        }
    )
    sql.upsert_circuit(
        {
            "circuit_id": "spa",
            "layout_version": "2023.mv1",
            "season_from": 2023,
            "season_to": 2024,
            "circuit_name": "Spa-Francorchamps",
            "country": "Belgium",
            "locality": "Spa",
            "source": "multiviewer",
            "geometry": [{"x": 0.0, "y": 0.0, "d": 0.0}, {"x": 10.0, "y": 0.0, "d": 10.0}],
            "corners": [{"number": 1, "x": 10.0, "y": 0.0, "distance_m": 10.0}],
        }
    )
    sql.upsert_circuit(
        {
            "circuit_id": "spa",
            "layout_version": "2025.mv1",
            "season_from": 2025,
            "season_to": 2026,
            "circuit_name": "Spa 2025",
            "country": "Belgium",
            "locality": "Spa",
            "source": "multiviewer",
            "geometry": [{"x": 1.0, "y": 1.0, "d": 0.0}],
            "corners": [{"number": 1, "x": 1.0, "y": 1.0, "distance_m": 0.0}],
        }
    )
    # 2022 empty stub MUST lose to valid geometry layout
    c22 = sql.get_circuit("spa", season=2022)
    assert c22 is not None and c22["layout_version"] == "2023.mv1"
    # 2024 matches 2023.mv1 (both have geometry -> season range wins)
    c24 = sql.get_circuit("spa", season=2024)
    assert c24 is not None and c24["layout_version"] == "2023.mv1"
    # 2026 matches 2025.mv1
    c26 = sql.get_circuit("spa", season=2026)
    assert c26 is not None and c26["layout_version"] == "2025.mv1"
    # Alias lookup works
    assert sql.get_circuit("spa-francorchamps", season=2025)["layout_version"] == "2025.mv1"


def test_b20_h1_and_b21_m8_manifest_classification_and_leases(tmp_path: Path) -> None:
    assert classify_exception(RuntimeError("404 OpenF1 laps or drivers empty")) == FailureClass.TRANSIENT
    assert classify_exception(RuntimeError("OpenF1 laps or drivers empty")) == FailureClass.TRANSIENT
    assert classify_exception(RuntimeError("404 Not Found")) == FailureClass.PERMANENT_UNAVAILABLE

    req = httpx.Request("GET", "https://api.openf1.org/v1/laps")
    assert classify_exception(httpx.HTTPStatusError("err", request=req, response=httpx.Response(404, request=req))) == FailureClass.PERMANENT_UNAVAILABLE
    assert classify_exception(httpx.HTTPStatusError("err", request=req, response=httpx.Response(429, request=req))) == FailureClass.RATE_LIMIT
    assert classify_exception(httpx.HTTPStatusError("err", request=req, response=httpx.Response(401, request=req))) == FailureClass.AUTH_REQUIRED
    assert classify_exception(httpx.HTTPStatusError("err", request=req, response=httpx.Response(503, request=req))) == FailureClass.TRANSIENT

    sql = SQLiteStore(tmp_path / "ops.db")
    tracker = AcquisitionTracker(sql)
    # Zero-row completion MUST be rejected
    with pytest.raises(ValueError, match="record_count=0"):
        tracker.mark_completed("t:zero", "openf1", 2025, 1, "R", "laps", 1, 0)

    # Stale RUNNING lease is reclaimed; fresh RUNNING lease is untouched
    stale_ts = (datetime.now(timezone.utc) - timedelta(seconds=3600)).isoformat()
    fresh_ts = datetime.now(timezone.utc).isoformat()
    tracker.mark_running("t:stale", "openf1", 2025, 1, "R", "laps")
    tracker.mark_running("t:fresh", "openf1", 2025, 2, "R", "laps")
    with sql.connection() as conn:
        conn.execute("UPDATE acquisition_manifest SET updated_at = ? WHERE task_key = 't:stale'", (stale_ts,))
        conn.execute("UPDATE acquisition_manifest SET updated_at = ? WHERE task_key = 't:fresh'", (fresh_ts,))
    assert tracker.reclaim_stale_running(max_age_s=1800) == 1
    assert sql.get_manifest_entry("t:stale")["status"] == "FAILED"
    assert sql.get_manifest_entry("t:stale")["failure_class"] == FailureClass.TRANSIENT
    assert sql.get_manifest_entry("t:fresh")["status"] == "RUNNING"


def test_b16_source_precedence_and_partial_telemetry_guard(tmp_path: Path) -> None:
    assert should_replace_bundle("fastf1", 1000, 20, "openf1", 1000, 20) is False
    assert should_replace_bundle("openf1", 1000, 20, "openf1", 50, 1) is False
    assert should_replace_bundle("openf1", 1000, 20, "fastf1", 50, 1) is False
    assert should_replace_bundle("openf1", 1000, 20, "fastf1", 1000, 20) is True
    assert should_replace_bundle("fastf1", 1000, 20, "openf1", 1000, 20, force=True) is True

    assert telemetry_readiness_tier(1, 20) == "PARTIAL"
    assert telemetry_readiness_tier(1, 2) == "PARTIAL"
    assert telemetry_readiness_tier(9, 20) == "PARTIAL"
    assert telemetry_readiness_tier(10, 20) == "FULLY_SUPPORTED"
    assert telemetry_readiness_tier(0, 20) == "UNAVAILABLE"

    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    # Seed richer fastf1 laps
    duck.upsert_df(
        "laps",
        pd.DataFrame(
            [
                {
                    "season": 2025, "round_number": 1, "session_code": "R",
                    "driver_code": f"D{i:02d}", "driver_number": i, "constructor_id": "red_bull",
                    "lap_number": 1, "position": i, "lap_time_ms": 90000.0,
                    "sector1_ms": 30000.0, "sector2_ms": 30000.0, "sector3_ms": 30000.0,
                    "compound": "SOFT", "tyre_life": 1, "stint": 1,
                    "is_pit_out_lap": False, "is_pit_in_lap": False, "pit_duration_ms": None,
                    "track_status": "1", "is_accurate": True,
                    "speed_i1": None, "speed_i2": None, "speed_fl": None, "speed_st": None,
                    "lap_start_time_s": 0.0, "gap_to_leader_s": 0.0, "interval_s": 0.0,
                    "source": "fastf1",
                }
                for i in range(1, 13)
            ]
        ),
    )

    of_pipe = OpenF1HistoricalPipeline(sqlite=sql, duck=duck)

    class _FakeOpenF1:
        def fetch_drivers(self, sk):
            return [{"driver_number": 1, "name_acronym": "VER", "full_name": "Max Verstappen", "team_name": "Red Bull Racing"}]

        def fetch_laps(self, sk):
            return [{"driver_number": 1, "lap_number": 1, "date_start": "2025-03-01T14:00:00Z", "lap_duration": 90.0}]

        def fetch_stints(self, sk):
            return []

        def fetch_pit(self, sk):
            return []

        def fetch_race_control(self, sk):
            return []

        def fetch_weather(self, sk):
            return []

        def fetch_position(self, sk):
            return []

        def fetch_intervals(self, sk):
            return []

        def close(self):
            pass

    of_pipe.openf1 = _FakeOpenF1()  # type: ignore[assignment]
    res = of_pipe.acquire_race(
        {
            "season": 2025, "round_number": 1, "race_name": "Test GP",
            "circuit_id": "bahrain", "openf1_session_key": 100, "date_start": "2025-03-01T14:00:00Z",
        },
        include_telemetry=False,
    )
    assert res["status"] == "skipped_richer_existing"
    # Existing FastF1 laps MUST remain intact
    srcs = {r["source"] for r in duck.query("SELECT DISTINCT source FROM laps WHERE season=2025 AND round_number=1")}
    assert srcs == {"fastf1"}

    # Test 1-driver telemetry marked PARTIAL with failure details
    class _FakeOpenF1Tel(_FakeOpenF1):
        def fetch_drivers(self, sk):
            return [
                {"driver_number": i, "name_acronym": f"D{i:02d}", "full_name": f"Driver {i}", "team_name": "Red Bull Racing"}
                for i in range(1, 5)
            ]

        def fetch_laps(self, sk):
            return [
                {"driver_number": i, "lap_number": 1, "date_start": "2025-03-02T14:00:00Z", "lap_duration": 90.0}
                for i in range(1, 5)
            ]

        def fetch_car_data(self, sk, driver_number=None):
            if driver_number != 1:
                raise RuntimeError("boom")
            return [
                {"date": "2025-03-02T14:00:00Z", "speed": 200, "throttle": 100, "brake": 0, "n_gear": 6, "drs": 0, "rpm": 11000},
                {"date": "2025-03-02T14:00:01Z", "speed": 216, "throttle": 100, "brake": 0, "n_gear": 6, "drs": 0, "rpm": 11200},
            ]

        def fetch_location(self, sk, driver_number=None):
            return []

    of_pipe.openf1 = _FakeOpenF1Tel()  # type: ignore[assignment]
    res2 = of_pipe.acquire_race(
        {
            "season": 2025, "round_number": 2, "race_name": "Partial GP",
            "circuit_id": "jeddah", "openf1_session_key": 101, "date_start": "2025-03-02T14:00:00Z",
        },
        include_telemetry=True,
    )
    assert res2["status"] == "completed"
    assert res2["telemetry_tier"] == "PARTIAL"
    cov = [c for c in sql.get_coverage(2025) if c["round_number"] == 2 and c["channel"] == "telemetry"][0]
    assert cov["readiness_tier"] == "PARTIAL"
    assert cov["covered_drivers"] == 1
    assert "failed=3" in cov["notes"]


def test_b17_openf1_one_to_one_session_mapping(tmp_path: Path) -> None:
    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    duck.upsert_df(
        "races",
        pd.DataFrame(
            [
                {
                    "season": 2026, "round_number": 8, "race_name": "Spanish Grand Prix",
                    "official_name": "Spanish GP", "circuit_id": "catalunya",
                    "circuit_name": "Barcelona", "country": "Spain", "locality": "Montmelo",
                    "race_date": "2026-06-14", "status": "COMPLETED", "total_laps": 66,
                    "format": "conventional", "source": "jolpica",
                },
                {
                    "season": 2026, "round_number": 16, "race_name": "Madrid Grand Prix",
                    "official_name": "Madrid GP", "circuit_id": "madrid",
                    "circuit_name": "Madring", "country": "Spain", "locality": "Madrid",
                    "race_date": "2026-09-13", "status": "COMPLETED", "total_laps": 57,
                    "format": "conventional", "source": "jolpica",
                },
                {
                    "season": 2026, "round_number": 22, "race_name": "Las Vegas Grand Prix",
                    "official_name": "Las Vegas GP", "circuit_id": "vegas",
                    "circuit_name": "Las Vegas Strip", "country": "United States", "locality": "Las Vegas",
                    "race_date": "2026-11-21", "status": "COMPLETED", "total_laps": 50,
                    "format": "conventional", "source": "jolpica",
                },
            ]
        ),
    )

    of_pipe = OpenF1HistoricalPipeline(sqlite=sql, duck=duck)

    class _FakeSessClient:
        def fetch_sessions(self, year):
            return [
                # Only Barcelona exists in OpenF1; Madrid MUST NOT copy Barcelona's session_key!
                {
                    "session_name": "Race", "session_key": 7001, "meeting_key": 700,
                    "date_start": "2026-06-14T13:00:00+00:00", "country_name": "Spain", "location": "Barcelona",
                },
                # Las Vegas UTC date is Sunday Nov 22 while race_date is Saturday Nov 21 (+/- 1 day tolerance)
                {
                    "session_name": "Race", "session_key": 7022, "meeting_key": 722,
                    "date_start": "2026-11-22T04:00:00+00:00", "country_name": "United States", "location": "Las Vegas",
                },
            ]

        def close(self):
            pass

    of_pipe.openf1 = _FakeSessClient()  # type: ignore[assignment]
    matched = of_pipe.map_openf1_sessions([2026])
    by_round = {m["round_number"]: m["openf1_session_key"] for m in matched}
    assert by_round == {8: 7001, 22: 7022}
    assert 16 not in by_round


def test_b21_m6_openf1_lap_relative_distance(tmp_path: Path) -> None:
    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    of_pipe = OpenF1HistoricalPipeline(sqlite=sql, duck=duck)

    class _FakeO1:
        def fetch_car_data(self, sk, driver_number=None):
            return [
                {"date": "2025-03-01T14:00:00Z", "speed": 180, "throttle": 100, "brake": 0, "n_gear": 5, "drs": 0, "rpm": 10000},
                {"date": "2025-03-01T14:00:02Z", "speed": 180, "throttle": 100, "brake": 0, "n_gear": 5, "drs": 0, "rpm": 10000},
                # Lap 2 starts at t=10s -> distance_m MUST reset to 0.0!
                {"date": "2025-03-01T14:00:10Z", "speed": 180, "throttle": 100, "brake": 0, "n_gear": 5, "drs": 0, "rpm": 10000},
                {"date": "2025-03-01T14:00:11Z", "speed": 180, "throttle": 100, "brake": 0, "n_gear": 5, "drs": 0, "rpm": 10000},
            ]

        def fetch_location(self, sk, driver_number=None):
            return []

    of_pipe.openf1 = _FakeO1()  # type: ignore[assignment]
    laps_df = pd.DataFrame(
        [
            {"driver_number": 1, "lap_number": 1, "lap_start_time_s": 0.0},
            {"driver_number": 1, "lap_number": 2, "lap_start_time_s": 10.0},
        ]
    )
    tel = of_pipe._acquire_session_telemetry(
        999, 2025, 1, pd.Timestamp("2025-03-01T14:00:00Z"),
        {1: {"code": "VER", "constructor": "red_bull"}}, laps_df,
    )
    assert list(tel["lap_number"]) == [1, 1, 2, 2]
    assert float(tel.loc[0, "distance_m"]) == 0.0
    assert abs(float(tel.loc[1, "distance_m"]) - 100.0) < 1e-2
    assert float(tel.loc[2, "distance_m"]) == 0.0
    assert abs(float(tel.loc[3, "distance_m"]) - 50.0) < 1e-2
    assert (tel["distance_basis"] == "lap_relative_integrated_speed").all()


def test_b20_h3_orphan_quarantine_and_b21_m3_jolpica_laps(tmp_path: Path) -> None:
    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    # Seed an orphan round 99 that disappeared from the refreshed calendar
    duck.upsert_df(
        "races",
        pd.DataFrame(
            [
                {
                    "season": 2024, "round_number": 99, "race_name": "Phantom GP",
                    "official_name": "Phantom GP", "circuit_id": "bahrain",
                    "circuit_name": "Bahrain", "country": "Bahrain", "locality": "Sakhir",
                    "race_date": "2024-05-01", "status": "COMPLETED", "total_laps": 57,
                    "format": "conventional", "source": "jolpica",
                }
            ]
        ),
    )
    pipe = HistoricalAcquisitionPipeline(sqlite=sql, duck=duck)

    class _FakeJol:
        def fetch_season_calendar(self, season):
            return [
                {
                    "round": "1", "raceName": "Bahrain GP", "date": "2024-03-02", "time": "15:00:00Z",
                    "Circuit": {"circuitId": "bahrain", "circuitName": "Bahrain International Circuit", "Location": {"country": "Bahrain", "locality": "Sakhir"}},
                }
            ]

        def fetch_race_results(self, season, rnd):
            return [
                {
                    "position": "20", "positionText": "D", "grid": "0", "status": "Disqualified",
                    "points": "0", "laps": "57",
                    "Driver": {"driverId": "max_verstappen", "code": "VER", "permanentNumber": "1", "givenName": "Max", "familyName": "Verstappen"},
                    "Constructor": {"constructorId": "red_bull_racing", "name": "Red Bull Racing"},
                }
            ]

        def fetch_qualifying_results(self, season, rnd):
            return []

        def fetch_laps(self, season, rnd):
            return [
                {"number": "1", "Timings": [{"driverId": "de_vries", "position": "1", "time": "1:30.000"}]},
                {"number": "2", "Timings": [{"driverId": "de_vries", "position": "1", "time": ""}]},
                {"number": "3", "Timings": [{"driverId": "de_vries", "position": "1", "time": "1:31.000"}]},
            ]

        def fetch_pitstops(self, season, rnd):
            return []

        def close(self):
            pass

    pipe.jolpica = _FakeJol()  # type: ignore[assignment]
    meta = pipe.acquire_calendars_and_metadata([2024], include_jolpica_laps=True)
    assert meta["pruned_orphans"] == 1
    assert duck.query("SELECT status FROM races WHERE season=2024 AND round_number=99")[0]["status"] == "CANCELLED"
    sess_dt = duck.query("SELECT session_date_utc FROM sessions WHERE season=2024 AND round_number=1 AND session_code='R'")[0]["session_date_utc"]
    assert sess_dt == "2024-03-02T15:00:00Z"

    # B21-M7: grid 0 -> None, DSQ position -> None, constructor normalized
    sr = duck.query("SELECT constructor_id, grid_position, position FROM session_results WHERE season=2024 AND round_number=1 AND session_code='R'")[0]
    assert sr["constructor_id"] == "red_bull"
    assert sr["grid_position"] is None
    assert sr["position"] is None

    # B21-M3: canonical driver code DEV, missing lap time NaN (not 0s), is_accurate=False
    laps = duck.query_df("SELECT driver_code, lap_number, lap_time_ms, lap_start_time_s, is_accurate FROM laps WHERE season=2024 AND round_number=1 ORDER BY lap_number")
    assert set(laps["driver_code"]) == {"DEV"}
    assert pd.isna(laps.loc[1, "lap_time_ms"])
    assert pd.isna(laps.loc[1, "lap_start_time_s"])
    assert bool(laps.loc[1, "is_accurate"]) is False
    # After a missing lap duration, cumulative start time stays NaN
    assert pd.isna(laps.loc[2, "lap_start_time_s"])


def test_b21_m4_fastf1_client_guards(tmp_path: Path) -> None:
    client = FastF1Client()

    class _FakeSess:
        results = pd.DataFrame(
            [
                {
                    "Abbreviation": "VER", "DriverNumber": "1", "FullName": "Max Verstappen",
                    "TeamName": "Oracle Red Bull Racing", "GridPosition": 0, "Position": 1,
                    "Status": "Disqualified", "Points": 0.0, "Laps": 50,
                }
            ]
        )
        laps = pd.DataFrame(
            [
                {
                    "Driver": "VER", "DriverNumber": "1", "Team": "Oracle Red Bull Racing",
                    "LapNumber": 1, "Position": 1,
                    "Time": pd.Timedelta(seconds=90), "LapStartTime": pd.Timedelta(seconds=0),
                    "LapTime": pd.Timedelta(seconds=90), "PitInTime": pd.Timedelta(seconds=85),
                    "PitOutTime": pd.NaT, "TrackStatus": np.nan, "IsAccurate": True,
                },
                {
                    "Driver": "VER", "DriverNumber": "1", "Team": "Oracle Red Bull Racing",
                    "LapNumber": 2, "Position": 1,
                    "Time": pd.Timedelta(seconds=400), "LapStartTime": pd.Timedelta(seconds=90),
                    "LapTime": pd.Timedelta(seconds=310), "PitInTime": pd.NaT,
                    "PitOutTime": pd.Timedelta(seconds=335),  # 250s red-flag pit stop!
                    "TrackStatus": "5", "IsAccurate": True,
                },
            ]
        )

    res_df = client._extract_results(_FakeSess(), 2025, 1, "R")
    assert res_df.loc[0, "constructor_id"] == "red_bull"
    assert pd.isna(res_df.loc[0, "grid_position"])
    assert pd.isna(res_df.loc[0, "position"])

    laps_df = client._extract_laps(_FakeSess(), 2025, 1, "R", res_df)
    assert laps_df.loc[0, "track_status"] == "1"  # Never "nan"!
    assert bool(laps_df.loc[0, "is_pit_in_lap"]) is True
    assert float(laps_df.loc[1, "pit_duration_ms"]) == 250000.0  # Red-flag pit duration retained!
    assert bool(laps_df.loc[1, "is_accurate"]) is False

    # Pre-race and post-race telemetry samples must get lap_number = NA (not clipped to 1 / 2)
    class _FakeDriverLaps(pd.DataFrame):
        def get_telemetry(self, frequency="original"):
            return pd.DataFrame(
                {
                    "SessionTime": pd.to_timedelta([-5.0, 45.0, 420.0], unit="s"),
                    "Distance": [0.0, 1000.0, 5000.0],
                    "Speed": [0.0, 250.0, 50.0],
                    "Source": ["car", "car", "car"],
                }
            )

    class _FakeLaps(pd.DataFrame):
        def pick_drivers(self, drv):
            return _FakeDriverLaps(self[self["Driver"] == drv])

    class _FakeTelSess:
        car_data = {"1": pd.DataFrame()}
        laps = _FakeLaps(_FakeSess.laps)

    tel_df = client._extract_telemetry(_FakeTelSess(), 2025, 1, "R")
    assert pd.isna(tel_df.loc[0, "lap_number"])
    assert int(tel_df.loc[1, "lap_number"]) == 1
    assert pd.isna(tel_df.loc[2, "lap_number"])
    assert client.last_telemetry_meta["covered_drivers"] == 1


def test_b20_h5_processing_pipeline_isolates_failures_and_resets_heartbeat(tmp_path: Path) -> None:
    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    for rnd in (1, 2):
        duck.upsert_df(
            "races",
            pd.DataFrame(
                [
                    {
                        "season": 2024, "round_number": rnd, "race_name": f"GP {rnd}",
                        "official_name": f"GP {rnd}", "circuit_id": "bahrain",
                        "circuit_name": "Bahrain", "country": "BH", "locality": "Sakhir",
                        "race_date": f"2024-03-0{rnd}", "status": "COMPLETED", "total_laps": 57,
                        "format": "conventional", "source": "test",
                    }
                ]
            ),
        )
        duck.upsert_df(
            "laps",
            pd.DataFrame(
                [
                    {
                        "season": 2024, "round_number": rnd, "session_code": "R",
                        "driver_code": "VER", "driver_number": 1, "constructor_id": "red_bull",
                        "lap_number": 1, "position": 1, "lap_time_ms": 90000.0,
                        "sector1_ms": 30000.0, "sector2_ms": 30000.0, "sector3_ms": 30000.0,
                        "compound": "SOFT", "tyre_life": 1, "stint": 1,
                        "is_pit_out_lap": False, "is_pit_in_lap": False, "pit_duration_ms": None,
                        "track_status": "1", "is_accurate": True,
                        "speed_i1": None, "speed_i2": None, "speed_fl": None, "speed_st": None,
                        "lap_start_time_s": 0.0, "gap_to_leader_s": 0.0, "interval_s": 0.0,
                        "source": "test",
                    }
                ]
            ),
        )

    proc = AnalyticalProcessingPipeline(sqlite=sql, duck=duck)

    def _boom_on_r1(s, rnd, cid, tel_df):
        if rnd == 1:
            raise RuntimeError("corrupt race")
        return 0

    proc.encounters.process_race = _boom_on_r1  # type: ignore[method-assign]
    proc.overtakes.process_race = lambda *a, **kw: 0  # type: ignore[method-assign]
    proc.incidents.process_race = lambda *a, **kw: 0  # type: ignore[method-assign]
    proc.driver_con.build_driver_profiles = lambda *a, **kw: 0  # type: ignore[method-assign]

    out = proc.run_all(season=2024)
    assert out["races_processed"] == 1
    assert out["races_failed"] == 1
    assert out["failed_races"][0]["round"] == 1
    workers = [w for w in sql.list_workers() if w["worker_id"] == "proc-worker-1"]
    assert workers and workers[0]["status"] == "IDLE"
    cov = [c for c in sql.get_coverage(2024) if c["round_number"] == 1 and c["channel"] == "analytics_bundle"][0]
    assert cov["status"] == "FAILED"
    assert cov["readiness_tier"] == "DEGRADED"


def test_b20_h8_reliability_excludes_dns_dsq_and_retired_unknown(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    rows = [
        ("VER", "Red Bull Racing", "Finished"),
        ("PER", "red_bull", "+1 Lap"),
        ("LAW", "red_bull_racing", "Engine"),
        ("TSU", "red_bull", "Retired"),
        ("RIC", "red_bull", "Disqualified"),
        ("HAD", "red_bull", "Did not start"),
    ]
    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {
                    "season": 2025, "round_number": i + 1, "session_code": "R",
                    "driver_code": drv, "driver_number": i + 1, "driver_name": drv,
                    "constructor_id": cid, "constructor_name": cid,
                    "grid_position": 1, "position": 1, "status": st,
                    "points": 0.0, "laps_completed": 50, "time_text": None,
                    "q1_ms": None, "q2_ms": None, "q3_ms": None,
                    "fastest_lap_rank": None, "source": "test",
                }
                for i, (drv, cid, st) in enumerate(rows)
            ]
        ),
    )
    eng = ReliabilityIntelligenceEngine(duck)
    stats = eng.get_constructor_reliability(season=2025)
    assert len(stats) == 1
    rb = stats[0]
    assert rb["constructor_id"] == "red_bull"
    # DNS and DSQ excluded from car_starts (6 - 2 = 4)
    assert rb["car_starts"] == 4
    assert rb["finishes"] == 2
    assert rb["mechanical_dnfs"] == 1
    assert rb["unknown_retirements"] == 1
    assert rb["dsq_count"] == 1
    assert rb["dns_count"] == 1
    assert rb["mechanical_dnf_rate"] == 0.25

    pu = eng.optimize_component_replacement("Oracle Red Bull Racing", current_unit_races=4, elements_used_so_far=2, season=2026)
    assert pu["constructor_id"] == "red_bull"
    assert pu["regulation_context"]["next_element_number"] == 3


def test_b20_h4_import_f1db_future_incomplete_and_sha_warning(tmp_path: Path) -> None:
    zip_path = tmp_path / "f1db_mock.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("f1db-circuits.csv", "id,fullName,countryId,placeName\nspa-francorchamps,Spa,belgium,Spa\n")
        zf.writestr("f1db-countries.csv", "id,name\nbelgium,Belgium\n")
        zf.writestr("f1db-drivers.csv", "id,abbreviation,name\nmax-verstappen,VER,Max Verstappen\n")
        zf.writestr("f1db-constructors.csv", "id,name\nred-bull,Red Bull\n")
        zf.writestr("f1db-grands-prix.csv", "id,fullName\nbelgian-grand-prix,Belgian Grand Prix\n")
        zf.writestr(
            "f1db-races.csv",
            "id,year,round,circuitId,grandPrixId,officialName,date,time,qualifyingDate,qualifyingTime,scheduledLaps,laps,sprintRaceLaps\n"
            "r1,2027,1,spa-francorchamps,belgian-grand-prix,Belgian GP,2025-07-27,13:00,2025-07-26,14:00,44,44,\n"
            "r2,2027,2,spa-francorchamps,belgian-grand-prix,Future GP,2099-07-27,13:00,2099-07-26,14:00,44,44,\n"
            "r3,2027,3,spa-francorchamps,belgian-grand-prix,Incomplete GP,2025-08-01,13:00,2025-07-31,14:00,44,44,\n",
        )
        zf.writestr("f1db-races-fastest-laps.csv", "raceId,driverId,positionNumber\nr1,max-verstappen,1\n")
        zf.writestr(
            "f1db-races-race-results.csv",
            "raceId,year,round,driverId,constructorId,driverNumber,positionDisplayOrder,positionNumber,positionText,gridPositionNumber,reasonRetired,gap,gapLaps,points,laps,time\n"
            "r1,2027,1,max-verstappen,red-bull,1,1,1,1,0,,+0.000,,25,44,1:20:00\n",
        )
        zf.writestr(
            "f1db-races-qualifying-results.csv",
            "raceId,year,round,driverId,constructorId,driverNumber,positionDisplayOrder,positionNumber,positionText,q1,q2,q3,q1Millis,q2Millis,q3Millis\n"
            "r1,2027,1,max-verstappen,red-bull,1,1,1,1,1:45,1:44,1:43,105000,104000,103000\n",
        )

    script = Path(__file__).resolve().parents[1] / "scripts" / "import_f1db.py"
    data_dir = tmp_path / "data"
    # Non-strict SHA mismatch warns but imports 2027 (no hardcoded 2026 cap!), skips future & incomplete rounds
    proc = subprocess.run(
        [sys.executable, str(script), str(zip_path), "--seasons", "2027", "--data-dir", str(data_dir)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["races"] == 1
    assert len(summary["skipped_rounds"]) == 2
    assert "SHA-256 mismatch" in proc.stderr

    # Strict SHA mismatch exits non-zero
    proc_strict = subprocess.run(
        [sys.executable, str(script), str(zip_path), "--seasons", "2027", "--data-dir", str(data_dir), "--strict-sha256"],
        capture_output=True, text=True, check=False,
    )
    assert proc_strict.returncode != 0


def test_b21_l1_codex_bridge_no_hardcoded_user_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("APEX_CODEX_ROOT", raising=False)
    monkeypatch.delenv("APEX_DEFAULT_PROJECT_DB", raising=False)
    with pytest.raises(ValueError, match="APEX_CODEX_ROOT"):
        CodexInteroperabilityBridge(
            sqlite=SQLiteStore(tmp_path / "ops.db"),
            duck=DuckStore(tmp_path / "an.duckdb", tmp_path / "pq"),
        )
    # Explicit path works and default_db unset returns cleanly without touching personal paths
    bridge = CodexInteroperabilityBridge(
        codex_root=tmp_path / "codex",
        sqlite=SQLiteStore(tmp_path / "ops2.db"),
        duck=DuckStore(tmp_path / "an2.duckdb", tmp_path / "pq2"),
    )
    res = bridge.import_default_project_2024_openf1()
    assert res["upgraded_races"] == 0
    assert "APEX_DEFAULT_PROJECT_DB" in res["reason"]
