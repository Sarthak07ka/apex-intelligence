from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from apex.api.main import app
from apex.config import settings
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.tournament import PredictionTournamentEngine
from tests.conftest import snapshot_production_hashes


def test_production_artifacts_remain_byte_for_byte_unchanged(isolate_test_environment, tmp_path) -> None:
    """
    Regression gate: verifies settings isolation AND proves that executing
    API routes and tournament model training in pytest does NOT modify a single byte
    of production models, registries, or historical databases.
    """
    assert str(tmp_path.parent) in str(settings.apex_data_dir) or "apex_iso" in str(settings.apex_data_dir)
    assert "apex_iso" in str(settings.apex_registry_dir)

    baseline = isolate_test_environment["baseline_hashes"]

    # Exercise PredictionTournamentEngine with isolated dirs
    sql = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    rows = []
    res = []
    for rnd in (1, 2, 3, 4):
        for pos, drv in [(1, "VER"), (2, "NOR"), (3, "LEC")]:
            res.append({"season": 2024, "round_number": rnd, "session_code": "R", "driver_code": drv, "driver_number": pos, "driver_name": drv, "constructor_id": "t", "constructor_name": "Team", "grid_position": pos, "position": pos, "status": "Finished", "points": 10.0, "laps_completed": 15, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": None, "source": "iso"})
            for ln in range(1, 16):
                rows.append({"season": 2024, "round_number": rnd, "session_code": "R", "driver_code": drv, "driver_number": pos, "constructor_id": "t", "lap_number": ln, "position": pos if ln < 8 else (3 - pos if pos <= 2 else 3), "lap_time_ms": 88000.0 + pos * 100.0, "sector1_ms": 29000.0, "sector2_ms": 30000.0, "sector3_ms": 29000.0, "compound": "MEDIUM", "tyre_life": ln, "stint": 1, "is_pit_out_lap": False, "is_pit_in_lap": False, "pit_duration_ms": None, "track_status": "1", "is_accurate": True, "speed_i1": 300.0, "speed_i2": 300.0, "speed_fl": 290.0, "speed_st": 310.0, "lap_start_time_s": ln * 88.0, "gap_to_leader_s": 0.0 if pos == 1 else 0.7, "interval_s": 0.0 if pos == 1 else 0.7, "source": "iso"})
    duck.upsert_df("races", pd.DataFrame([{"season": 2024, "round_number": r, "race_name": f"R{r}", "official_name": f"R{r}", "circuit_id": "c", "circuit_name": "C", "country": "X", "locality": "Y", "race_date": f"2024-0{r}-01", "status": "COMPLETED", "total_laps": 15, "format": "conventional", "source": "iso"} for r in (1, 2, 3, 4)]))
    duck.upsert_df("session_results", pd.DataFrame(res))
    duck.upsert_df("laps", pd.DataFrame(rows))

    PredictionTournamentEngine(sql, duck).run_all()

    client = TestClient(app)
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/predictive/codex-audit-holdout").status_code == 200
    assert client.get("/api/v1/contracts").status_code == 200

    after = snapshot_production_hashes()
    assert after == baseline, f"Test suite mutated production artifact hashes: {set(after.items()) ^ set(baseline.items())}"
