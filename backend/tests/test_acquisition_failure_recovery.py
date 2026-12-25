from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.codex_bridge import CodexInteroperabilityBridge
from apex.acquisition.jolpica_client import JolpicaClient
from apex.acquisition.pipeline import HistoricalAcquisitionPipeline
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


class _FakeJolpica:
    def __init__(self, results_ready_on: int = 1) -> None:
        self.calls = 0
        self.results_ready_on = results_ready_on

    def fetch_season_calendar(self, season: int):
        return [
            {
                "round": "1",
                "raceName": "Bahrain Grand Prix",
                "date": "2024-03-02",
                "Circuit": {
                    "circuitId": "bahrain",
                    "circuitName": "Bahrain International Circuit",
                    "Location": {"country": "Bahrain", "locality": "Sakhir"},
                },
            }
        ]

    def fetch_race_results(self, season: int, rnd: int):
        self.calls += 1
        if self.calls < self.results_ready_on:
            return []
        return [
            {
                "position": "1",
                "Driver": {"code": "VER", "permanentNumber": "1", "givenName": "Max", "familyName": "Verstappen"},
                "Constructor": {"constructorId": "red_bull", "name": "Red Bull"},
                "grid": "1",
                "status": "Finished",
                "points": "25",
                "laps": "57",
            }
        ]

    def fetch_qualifying_results(self, season: int, rnd: int):
        return []

    def close(self) -> None:
        pass


def test_metadata_refresh_retries_empty_results_and_preserves_enrichment(tmp_path: Path) -> None:
    pipe = HistoricalAcquisitionPipeline(
        sqlite=SQLiteStore(tmp_path / "ops.db"),
        duck=DuckStore(tmp_path / "analytics.duckdb", tmp_path / "pq"),
    )
    fake = _FakeJolpica(results_ready_on=2)
    pipe.jolpica = fake  # type: ignore[assignment]

    pipe.acquire_calendars_and_metadata([2024])
    failed = pipe.sqlite.get_manifest_entry("jolpica:2024:01:R:results")
    assert failed is not None and failed["failure_class"] == "TRANSIENT"

    # A later run must retry the empty result response and compute scheduled laps.
    pipe.acquire_calendars_and_metadata([2024])
    races = pipe.duck.query("SELECT season, round_number, total_laps FROM races")
    assert races == [{"season": 2024, "round_number": 1, "total_laps": 57}]

    # Enriched session keys survive a metadata refresh rerun.
    import pandas as pd

    pipe.duck.upsert_df(
        "sessions",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 1,
                    "session_code": "R",
                    "session_name": "Race",
                    "session_date_utc": "2024-03-02T15:00:00Z",
                    "status": "COMPLETED",
                    "openf1_session_key": 9999,
                    "openf1_meeting_key": 8888,
                    "source": "openf1",
                }
            ]
        ),
    )
    pipe.acquire_calendars_and_metadata([2024])
    assert pipe.duck.query("SELECT total_laps FROM races WHERE season=2024 AND round_number=1")[0]["total_laps"] == 57
    sess = pipe.duck.query(
        "SELECT openf1_session_key, openf1_meeting_key FROM sessions WHERE season=2024 AND round_number=1 AND session_code='R'"
    )[0]
    assert sess["openf1_session_key"] == 9999 and sess["openf1_meeting_key"] == 8888


def test_jolpica_laps_pagination_uses_actual_page_size(monkeypatch) -> None:
    class _Resp:
        status_code = 200
        content = b"{}"

        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    all_laps = [{"number": n} for n in range(1, 4)]
    offsets = []

    class _Http:
        def get(self, url, params=None):
            offsets.append(params["offset"])
            start = params["offset"]
            # Server caps pages at 2 rows even though limit=100 was requested.
            return _Resp({"MRData": {"total": "3", "RaceTable": {"Races": [{"Laps": all_laps[start : start + 2]}]}}})

    client = JolpicaClient(base_url="http://mock.invalid")
    client.client = _Http()  # type: ignore[assignment]
    assert client.fetch_laps(2024, 1) == all_laps
    assert offsets == [0, 2]


def test_codex_partial_and_empty_database_imports(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "analytics.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    codex_root = tmp_path / "codex"
    (codex_root / "backend" / "data").mkdir(parents=True)
    (codex_root / "research" / "data").mkdir(parents=True)
    # Real empty databases (no schema yet) must not crash the bridge.
    sqlite3.connect(codex_root / "backend" / "data" / "apex.sqlite").close()
    empty_default = tmp_path / "empty_default.sqlite"
    sqlite3.connect(empty_default).close()

    bridge = CodexInteroperabilityBridge(codex_root=codex_root, sqlite=sqlite, duck=duck)
    bridge.snapshot_dir = tmp_path / "snapshots"
    bridge.snapshot_dir.mkdir()

    jolpica_empty = bridge.import_jolpica_laps_and_pits()
    assert jolpica_empty["imported_races"] == 0
    default_empty = bridge.import_default_project_2024_openf1(default_db=empty_default)
    assert default_empty["upgraded_races"] == 0

    # Analysis snapshot: one malformed telemetry sample must not discard valid telemetry/laps.
    drivers = [
        {"driver_number": 1, "name_acronym": "VER", "full_name": "Max Verstappen", "team_name": "Red Bull"},
        {"driver_number": 2, "name_acronym": "PER", "full_name": "Sergio Perez", "team_name": "Red Bull"},
    ]
    laps = [
        {
            "driver_number": dn,
            "lap_number": ln,
            "date_start": "2024-03-02T15:00:00+00:00",
            "lap_duration": 90.0,
            "duration_sector_1": 30.0,
            "duration_sector_2": 30.0,
            "duration_sector_3": 30.0,
            "st_speed": 300,
        }
        for dn in (1, 2)
        for ln in (1, 2)
    ]

    def _make_analysis(path: Path, *, with_car_data: bool, date: str) -> None:
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE samples (endpoint TEXT, driver INTEGER, time_us INTEGER, payload TEXT)")
        for drv in drivers:
            con.execute("INSERT INTO samples VALUES ('drivers', NULL, NULL, ?)", (json.dumps(drv),))
        for lap in laps:
            con.execute(
                "INSERT INTO samples VALUES ('laps', NULL, NULL, ?)",
                (json.dumps({**lap, "date_start": date}),),
            )
        if with_car_data:
            con.execute(
                "INSERT INTO samples VALUES ('car_data', 1, 1, ?)",
                (json.dumps({"date": date, "speed": 200, "throttle": 100, "brake": 0, "n_gear": 6, "rpm": 10000, "drs": 0}),),
            )
            con.execute(
                "INSERT INTO samples VALUES ('car_data', 1, 2000000, ?)",
                (json.dumps({"date": "2024-03-02T15:00:02+00:00", "speed": 210, "throttle": 100, "brake": 0, "n_gear": 6, "rpm": 10500, "drs": 0}),),
            )
            con.execute("INSERT INTO samples VALUES ('car_data', 2, 1, '{bad json')")
        con.commit()
        con.close()

    data_dir = codex_root / "research" / "data"
    _make_analysis(data_dir / "2024_1_analysis.sqlite", with_car_data=True, date="2024-03-02T15:00:00+00:00")
    _make_analysis(data_dir / "2024_2_analysis.sqlite", with_car_data=False, date="2024-03-09T15:00:00+00:00")

    res = bridge.import_analysis_sqlites(include_telemetry=True)
    assert res["failed"] == []
    assert res["imported_races"] == 2
    assert res["imported_telemetry"] == 1
    assert duck.telemetry_path(2024, 1, "R").exists()
    tel = duck.query_telemetry_parquet(2024, 1, "R")
    assert len(tel) == 2 and set(tel["driver_code"]) == {"VER"}

    # A race with no telemetry must not be re-imported on every run.
    rerun = bridge.import_analysis_sqlites(include_telemetry=True)
    assert rerun["imported_races"] == 0
    assert "2024-02" in rerun["skipped_existing"]

    # Corrupt Jolpica race payload is isolated; later valid races still import.
    con = sqlite3.connect(codex_root / "backend" / "data" / "apex.sqlite")
    con.execute("CREATE TABLE details (season INTEGER, round INTEGER, kind TEXT, body TEXT)")
    lap_payload = json.dumps(
        [{"number": 1, "Timings": [{"driverId": "max_verstappen", "position": 1, "time": "1:30.000"}]}]
    )
    con.execute("INSERT INTO details VALUES (2023, 1, 'laps', ?)", (lap_payload,))
    con.execute("INSERT INTO details VALUES (2023, 2, 'laps', '{bad')")
    con.execute("INSERT INTO details VALUES (2023, 3, 'laps', ?)", (lap_payload,))
    # An already-richer OpenF1 race must never be downgraded by coarser Jolpica laps.
    con.execute("INSERT INTO details VALUES (2024, 1, 'laps', ?)", (lap_payload,))
    con.commit()
    con.close()

    bridge.create_consistent_snapshots()
    jol = bridge.import_jolpica_laps_and_pits()
    assert jol["imported_races"] == 2
    assert jol["failed"] == 1
    imported = {
        r["round_number"]
        for r in duck.query("SELECT DISTINCT round_number FROM laps WHERE season=2023 AND source='codex_snapshot:jolpica'")
    }
    assert imported == {1, 3}
    assert jol["skipped_richer_openf1"] == 1
    assert duck.query(
        "SELECT DISTINCT source FROM laps WHERE season=2024 AND round_number=1"
    ) == [{"source": "codex_snapshot:openf1"}]
