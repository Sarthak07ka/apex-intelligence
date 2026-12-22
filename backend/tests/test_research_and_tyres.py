from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.drivers_constructors import DriverConstructorIntelligence
from apex.processing.incidents import IncidentIntelligenceEngine
from apex.processing.tyres import TyreIntelligenceEngine
from apex.research.evidence_graph import EvidenceGraphEngine
from apex.research.query_builder import ResearchQueryBuilder
from apex.research.statistical_studies import ResearchPublicationEngine, wilson_ci


def _seed_analytical_db(sqlite: SQLiteStore, duck: DuckStore) -> None:
    duck.upsert_df(
        "races",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 12,
                    "race_name": "British Grand Prix",
                    "official_name": "British GP",
                    "circuit_id": "silverstone",
                    "circuit_name": "Silverstone",
                    "country": "UK",
                    "locality": "Silverstone",
                    "race_date": "2024-07-07",
                    "status": "COMPLETED",
                    "total_laps": 25,
                    "format": "conventional",
                    "source": "test",
                }
            ]
        ),
    )
    laps = []
    for ln in range(1, 26):
        for pos, drv, con, base in [
            (1, "HAM", "mercedes", 88000.0),
            (2, "VER", "red_bull", 88100.0),
            (3, "NOR", "mclaren", 88200.0),
        ]:
            laps.append(
                {
                    "season": 2024,
                    "round_number": 12,
                    "session_code": "R",
                    "driver_code": drv,
                    "driver_number": pos,
                    "constructor_id": con,
                    "lap_number": ln,
                    "position": pos,
                    "lap_time_ms": base + ln * 70.0,
                    "sector1_ms": 29000.0,
                    "sector2_ms": 30000.0,
                    "sector3_ms": 29000.0,
                    "compound": "MEDIUM" if ln < 14 else "HARD",
                    "tyre_life": ln if ln < 14 else ln - 13,
                    "stint": 1 if ln < 14 else 2,
                    "is_pit_out_lap": ln == 14,
                    "is_pit_in_lap": ln == 13,
                    "pit_duration_ms": 21500.0 if ln == 13 else None,
                    "track_status": "1",
                    "is_accurate": True,
                    "speed_i1": 300.0,
                    "speed_i2": 295.0,
                    "speed_fl": 290.0,
                    "speed_st": 315.0,
                    "lap_start_time_s": (ln - 1) * 88.0,
                    "gap_to_leader_s": (pos - 1) * 1.1,
                    "interval_s": 0.0 if pos == 1 else 1.1,
                    "source": "test",
                }
            )
    duck.upsert_df("laps", pd.DataFrame(laps))
    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "HAM", "driver_number": 1, "driver_name": "Hamilton", "constructor_id": "mercedes", "constructor_name": "Mercedes", "grid_position": 2, "position": 1, "status": "Finished", "points": 25.0, "laps_completed": 25, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 1, "source": "test"},
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "VER", "driver_number": 2, "driver_name": "Verstappen", "constructor_id": "red_bull", "constructor_name": "Red Bull", "grid_position": 4, "position": 2, "status": "Finished", "points": 18.0, "laps_completed": 25, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 2, "source": "test"},
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "NOR", "driver_number": 3, "driver_name": "Norris", "constructor_id": "mclaren", "constructor_name": "McLaren", "grid_position": 3, "position": 3, "status": "Finished", "points": 15.0, "laps_completed": 25, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 3, "source": "test"},
            ]
        ),
    )
    duck.upsert_df(
        "race_control",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 12,
                    "session_code": "R",
                    "event_time_s": 500.0,
                    "utc_time": "2024-07-07T14:10:00Z",
                    "lap_number": 6,
                    "category": "Other",
                    "flag": "YELLOW",
                    "scope": "Sector",
                    "sector": 2,
                    "driver_number": 3,
                    "message": "CAR 3 (NOR) SPUN AT TURN 9",
                    "source": "test",
                }
            ]
        ),
    )


def test_tyres_incidents_drivers_and_research(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    _seed_analytical_db(sqlite, duck)

    tyre_eng = TyreIntelligenceEngine(duck)
    stints = tyre_eng.analyze_race_stints(2024, 12)
    assert len(stints) == 6
    fc = tyre_eng.forecast_stint("MEDIUM", 10, 89000.0, horizon_laps=8, circuit_id="silverstone")
    assert len(fc["trajectory"]) == 8
    assert fc["trajectory"][0]["ci_low_ms"] < fc["trajectory"][0]["ci_high_ms"]

    inc_eng = IncidentIntelligenceEngine(sqlite, duck)
    n_inc = inc_eng.process_race(2024, 12, "silverstone")
    assert n_inc == 1
    exp = inc_eng.get_exposure_summary("silverstone")
    assert exp["total_incidents"] == 1

    dc_eng = DriverConstructorIntelligence(duck)
    assert dc_eng.build_driver_profiles(2024) == 3
    weak = dc_eng.get_constructor_weaknesses(2024)
    assert len(weak) == 3

    lo, hi = wilson_ci(15, 30)
    assert 0.3 < lo < 0.5 < hi < 0.7

    res_eng = ResearchPublicationEngine(sqlite, duck)
    studies = res_eng.run_all_studies()
    assert len(studies) == 6
    eg = EvidenceGraphEngine(sqlite, duck)
    g = eg.build_finding_graph("RES-001")
    assert g["found"] is True

    qb = ResearchQueryBuilder(duck)
    q = qb.execute_query(dataset="incidents", season=2024)
    assert q["summary"]["sample_size"] == 1


def test_research_totals_are_independent_of_preview_limit(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "research.duckdb", tmp_path / "parquet")
    duck.upsert_df(
        "overtakes",
        pd.DataFrame([
            {"overtake_id": "1", "season": 2024, "lap_number": 1, "is_genuine_on_track": False},
            {"overtake_id": "2", "season": 2024, "lap_number": 2, "is_genuine_on_track": True},
            {"overtake_id": "3", "season": 2025, "lap_number": 2, "is_genuine_on_track": True},
        ]),
    )
    duck.upsert_df(
        "incidents",
        pd.DataFrame([
            {"incident_id": "1", "season": 2024, "lap_number": 1},
            {"incident_id": "2", "season": 2024, "lap_number": 2},
            {"incident_id": "3", "season": 2025, "lap_number": 2},
        ]),
    )

    qb = ResearchQueryBuilder(duck)
    overtakes = qb.execute_query(dataset="overtakes", season=2024, limit=1)
    incidents = qb.execute_query(dataset="incidents", season=2024, limit=1)
    assert len(overtakes["rows"]) == len(incidents["rows"]) == 1
    assert overtakes["summary"] == {"sample_size": 2, "genuine_count": 1}
    assert incidents["summary"] == {"sample_size": 2}
