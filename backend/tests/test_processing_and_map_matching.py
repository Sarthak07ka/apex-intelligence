from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.encounters import CompetitiveEncounterEngine
from apex.processing.map_matching import GeospatialMapMatcher
from apex.processing.overtakes import OvertakeIntelligenceEngine


def test_map_matcher_phases_and_preceding() -> None:
    circ = {
        "circuit_id": "test_track",
        "length_m": 5000.0,
        "registration_uncertainty_m": 10.0,
        "corners": [
            {"number": 1, "x": 100.0, "y": 0.0, "distance_m": 400.0},
            {"number": 2, "x": 500.0, "y": 200.0, "distance_m": 1200.0},
            {"number": 3, "x": 900.0, "y": 0.0, "distance_m": 2400.0},
        ],
        "geometry": [{"x": 0.0, "y": 0.0, "d": 0.0, "speed": 200.0}],
    }
    mm = GeospatialMapMatcher(circ)
    assert mm.match_point(lap_distance_m=340.0)["phase"] == "CORNER_ENTRY"
    assert mm.match_point(lap_distance_m=405.0)["phase"] == "APEX"
    assert mm.match_point(lap_distance_m=460.0)["phase"] == "CORNER_EXIT"
    assert mm.preceding_corners(3, k=2) == [2, 1]


def test_overtake_classifier_adjudicated_cases(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")

    # Seed adjudicated cases: L1 opening lap, L3 genuine pass, L5 pit cycle, L7 temporary swap
    laps = []
    # Lap 1: HAM P1, VER P2
    # Lap 2: HAM P1, VER P2 (gap 0.8s)
    # Lap 3: VER P1, HAM P2 (genuine on-track pass!)
    # Lap 4: VER P1, HAM P2
    # Lap 5: HAM pits -> NOR P2, HAM P3 (pit cycle!)
    # Lap 6: NOR P2, HAM P3
    # Lap 7: HAM P2, NOR P3 (temporary swap)
    # Lap 8: NOR P2, HAM P3 (swapped back immediately)
    seq = [
        (1, [("HAM", 1, False, False, 0.0), ("VER", 2, False, False, 0.9), ("NOR", 3, False, False, 2.5)]),
        (2, [("HAM", 1, False, False, 0.0), ("VER", 2, False, False, 0.6), ("NOR", 3, False, False, 2.3)]),
        (3, [("VER", 1, False, False, 0.0), ("HAM", 2, False, False, 0.5), ("NOR", 3, False, False, 2.1)]),
        (4, [("VER", 1, False, False, 0.0), ("HAM", 2, False, False, 1.2), ("NOR", 3, False, False, 2.0)]),
        (5, [("VER", 1, False, False, 0.0), ("NOR", 2, False, False, 1.8), ("HAM", 3, True, False, 22.0)]),
        (6, [("VER", 1, False, False, 0.0), ("NOR", 2, False, False, 1.5), ("HAM", 3, False, True, 2.0)]),
        (7, [("VER", 1, False, False, 0.0), ("HAM", 2, False, False, 0.4), ("NOR", 3, False, False, 0.4)]),
        (8, [("VER", 1, False, False, 0.0), ("NOR", 2, False, False, 0.5), ("HAM", 3, False, False, 0.5)]),
    ]
    for ln, cars in seq:
        for drv, pos, pin, pout, intv in cars:
            laps.append(
                {
                    "season": 2024,
                    "round_number": 12,
                    "session_code": "R",
                    "driver_code": drv,
                    "driver_number": 1 if drv == "VER" else (44 if drv == "HAM" else 4),
                    "constructor_id": "test_team",
                    "lap_number": ln,
                    "position": pos,
                    "lap_time_ms": 88000.0,
                    "sector1_ms": 29000.0,
                    "sector2_ms": 30000.0,
                    "sector3_ms": 29000.0,
                    "compound": "MEDIUM",
                    "tyre_life": ln,
                    "stint": 1,
                    "is_pit_out_lap": pout,
                    "is_pit_in_lap": pin,
                    "pit_duration_ms": 21000.0 if pin else None,
                    "track_status": "1",
                    "is_accurate": True,
                    "speed_i1": 300.0,
                    "speed_i2": 300.0,
                    "speed_fl": 290.0,
                    "speed_st": 310.0,
                    "lap_start_time_s": ln * 88.0,
                    "gap_to_leader_s": intv,
                    "interval_s": intv,
                    "source": "test",
                }
            )
    duck.upsert_df("laps", pd.DataFrame(laps))
    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "VER", "driver_number": 1, "driver_name": "Verstappen", "constructor_id": "rbr", "constructor_name": "Red Bull", "grid_position": 2, "position": 1, "status": "Finished", "points": 25.0, "laps_completed": 8, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 1, "source": "test"},
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "NOR", "driver_number": 4, "driver_name": "Norris", "constructor_id": "mcl", "constructor_name": "McLaren", "grid_position": 3, "position": 2, "status": "Finished", "points": 18.0, "laps_completed": 8, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 2, "source": "test"},
                {"season": 2024, "round_number": 12, "session_code": "R", "driver_code": "HAM", "driver_number": 44, "driver_name": "Hamilton", "constructor_id": "mer", "constructor_name": "Mercedes", "grid_position": 1, "position": 3, "status": "Finished", "points": 15.0, "laps_completed": 8, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 3, "source": "test"},
            ]
        ),
    )

    enc_eng = CompetitiveEncounterEngine(sqlite, duck)
    assert enc_eng.process_race(2024, 12, "silverstone") >= 1

    ovt_eng = OvertakeIntelligenceEngine(sqlite, duck)
    ovt_eng.process_race(2024, 12, "silverstone")
    ovts = {o["overtake_id"]: o for o in duck.query("SELECT * FROM overtakes")}

    assert ovts["OVT-2024-12-L03-VER-HAM"]["event_class"] == "GENUINE_ON_TRACK"
    assert ovts["OVT-2024-12-L03-VER-HAM"]["is_genuine_on_track"] is True
    assert ovts["OVT-2024-12-L05-NOR-HAM"]["event_class"] == "PIT_CYCLE"
    assert ovts["OVT-2024-12-L05-NOR-HAM"]["is_genuine_on_track"] is False
    assert ovts["OVT-2024-12-L07-HAM-NOR"]["event_class"] == "TEMPORARY_EXCHANGE"
    assert ovts["OVT-2024-12-L07-HAM-NOR"]["is_genuine_on_track"] is False
