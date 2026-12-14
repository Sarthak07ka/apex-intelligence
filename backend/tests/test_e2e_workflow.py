from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.tournament import PredictionTournamentEngine
from apex.processing.pipeline import AnalyticalProcessingPipeline
from apex.research.copilot import ResearchCopilotEngine
from apex.research.evidence_graph import EvidenceGraphEngine
from apex.research.statistical_studies import ResearchPublicationEngine
from apex.simulation.pit_wall import VirtualPitWallEngine


def test_full_vertical_slice_e2e(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")

    sqlite.upsert_circuit(
        {
            "circuit_id": "test_gp",
            "layout_version": "2024.v1",
            "season_from": 2024,
            "season_to": 2024,
            "circuit_name": "Test Circuit",
            "country": "UK",
            "locality": "Test",
            "length_m": 5000.0,
            "rotation_deg": 0.0,
            "source": "test",
            "registration_uncertainty_m": 10.0,
            "overtaking_assistance_type": "DRS",
            "geometry": [{"x": float(i * 50), "y": float((i % 5) * 40), "d": float(i * 100), "speed": 200.0} for i in range(50)],
            "corners": [{"number": 1, "x": 200.0, "y": 40.0, "distance_m": 400.0}, {"number": 2, "x": 800.0, "y": 80.0, "distance_m": 1600.0}],
        }
    )

    races = []
    results = []
    laps = []
    for rnd in (1, 2, 3, 4):
        races.append(
            {
                "season": 2024,
                "round_number": rnd,
                "race_name": f"Test GP {rnd}",
                "official_name": f"Test GP {rnd}",
                "circuit_id": "test_gp",
                "circuit_name": "Test Circuit",
                "country": "UK",
                "locality": "Test",
                "race_date": f"2024-0{rnd}-01",
                "status": "COMPLETED",
                "total_laps": 18,
                "format": "conventional",
                "source": "test",
            }
        )
        for d, num, con, gp, fp in [("VER", 1, "rbr", 1, 1), ("NOR", 4, "mcl", 3, 2), ("LEC", 16, "fer", 2, 3)]:
            results.append(
                {
                    "season": 2024,
                    "round_number": rnd,
                    "session_code": "R",
                    "driver_code": d,
                    "driver_number": num,
                    "driver_name": d,
                    "constructor_id": con,
                    "constructor_name": con,
                    "grid_position": gp,
                    "position": fp,
                    "status": "Finished",
                    "points": 25.0 if fp == 1 else (18.0 if fp == 2 else 15.0),
                    "laps_completed": 18,
                    "time_text": None,
                    "q1_ms": None,
                    "q2_ms": None,
                    "q3_ms": None,
                    "fastest_lap_rank": 1,
                    "source": "test",
                }
            )
        for ln in range(1, 19):
            # NOR overtakes LEC on lap 9
            order = [("VER", 1), ("LEC", 2), ("NOR", 3)] if ln < 9 else [("VER", 1), ("NOR", 2), ("LEC", 3)]
            for d, pos in order:
                laps.append(
                    {
                        "season": 2024,
                        "round_number": rnd,
                        "session_code": "R",
                        "driver_code": d,
                        "driver_number": 1 if d == "VER" else (4 if d == "NOR" else 16),
                        "constructor_id": "rbr" if d == "VER" else ("mcl" if d == "NOR" else "fer"),
                        "lap_number": ln,
                        "position": pos,
                        "lap_time_ms": 88000.0 + pos * 180.0 - (350.0 if d == "NOR" and ln >= 7 else 0.0),
                        "sector1_ms": 29000.0,
                        "sector2_ms": 30000.0,
                        "sector3_ms": 29000.0,
                        "compound": "MEDIUM" if ln < 12 else "HARD",
                        "tyre_life": ln if ln < 12 else ln - 11,
                        "stint": 1 if ln < 12 else 2,
                        "is_pit_out_lap": ln == 12 and d == "VER",
                        "is_pit_in_lap": ln == 11 and d == "VER",
                        "pit_duration_ms": 21000.0 if (ln == 11 and d == "VER") else None,
                        "track_status": "1",
                        "is_accurate": True,
                        "speed_i1": 300.0,
                        "speed_i2": 295.0,
                        "speed_fl": 290.0,
                        "speed_st": 315.0,
                        "lap_start_time_s": (ln - 1) * 88.0,
                        "gap_to_leader_s": (pos - 1) * 0.9,
                        "interval_s": 0.0 if pos == 1 else 0.75,
                        "source": "test",
                    }
                )

    duck.upsert_df("races", pd.DataFrame(races))
    duck.upsert_df("session_results", pd.DataFrame(results))
    duck.upsert_df("laps", pd.DataFrame(laps))

    proc = AnalyticalProcessingPipeline(sqlite, duck)
    p_res = proc.run_all()
    assert p_res["races_processed"] == 4
    assert len(duck.query("SELECT * FROM overtakes WHERE is_genuine_on_track = TRUE")) >= 4

    tourn = PredictionTournamentEngine(sqlite, duck)
    t_res = tourn.run_all()
    assert t_res["status"] == "completed"
    assert t_res["leakage_audit"]["passed"] is True
    assert t_res["registered_models"] >= 8

    res_eng = ResearchPublicationEngine(sqlite, duck)
    studies = res_eng.run_all_studies()
    assert len(studies) == 6
    assert EvidenceGraphEngine(sqlite, duck).build_finding_graph("RES-001")["found"] is True

    pw = VirtualPitWallEngine(duck).get_pit_wall_briefing(2024, 1, 10, "NOR")
    assert pw["supported"] is True
    assert len(pw["ranked_strategies"]) >= 3

    cp = ResearchCopilotEngine(sqlite, duck).ask("Compare NOR and VER overtake evidence")
    assert len(cp["citations"]) >= 1
