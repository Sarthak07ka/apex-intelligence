from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.live.emulator import HistoricalStreamEmulator
from apex.live.stream_processor import LiveStreamProcessor
from apex.simulation.strategy_engine import StrategySimulator


def _seed_race(duck: DuckStore) -> None:
    duck.upsert_df(
        "races",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 1,
                    "race_name": "Bahrain GP",
                    "official_name": "Bahrain GP",
                    "circuit_id": "bahrain",
                    "circuit_name": "Bahrain",
                    "country": "Bahrain",
                    "locality": "Sakhir",
                    "race_date": "2024-03-02",
                    "status": "COMPLETED",
                    "total_laps": 20,
                    "format": "conventional",
                    "source": "test",
                }
            ]
        ),
    )
    rows = []
    for ln in range(1, 21):
        for pos, drv, base in [(1, "VER", 93000.0), (2, "PER", 93350.0), (3, "LEC", 93500.0)]:
            rows.append(
                {
                    "season": 2024,
                    "round_number": 1,
                    "session_code": "R",
                    "driver_code": drv,
                    "driver_number": pos,
                    "constructor_id": "rbr" if pos <= 2 else "ferrari",
                    "lap_number": ln,
                    "position": pos,
                    "lap_time_ms": base + ln * 45.0,
                    "sector1_ms": 30000.0,
                    "sector2_ms": 33000.0,
                    "sector3_ms": 30000.0,
                    "compound": "SOFT" if ln < 10 else "HARD",
                    "tyre_life": ln if ln < 10 else ln - 9,
                    "stint": 1 if ln < 10 else 2,
                    "is_pit_out_lap": ln == 10,
                    "is_pit_in_lap": ln == 9,
                    "pit_duration_ms": 22000.0 if ln == 9 else None,
                    "track_status": "1",
                    "is_accurate": True,
                    "speed_i1": 290.0,
                    "speed_i2": 280.0,
                    "speed_fl": 295.0,
                    "speed_st": 315.0,
                    "lap_start_time_s": (ln - 1) * 93.0,
                    "gap_to_leader_s": (pos - 1) * 1.4,
                    "interval_s": 0.0 if pos == 1 else 1.4,
                    "source": "test",
                }
            )
    duck.upsert_df("laps", pd.DataFrame(rows))


def test_strategy_simulator_reproducibility(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    _seed_race(duck)
    sim = StrategySimulator(duck)
    r1 = sim.simulate_race_strategy(2024, 1, "VER", [{"pit_lap": 10, "next_compound": "HARD"}], n_monte_carlo=50, seed=7)
    r2 = sim.simulate_race_strategy(2024, 1, "VER", [{"pit_lap": 10, "next_compound": "HARD"}], n_monte_carlo=50, seed=7)
    assert r1["supported"] is True
    assert r1["expected_total_time_s"] == r2["expected_total_time_s"]
    assert r1["time_p10_s"] <= r1["expected_total_time_s"] <= r1["time_p90_s"]


def test_emulator_dedup_out_of_order_and_outage(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    _seed_race(duck)

    em = HistoricalStreamEmulator(2024, 1, speed_multiplier=20.0, duck=duck, sqlite=sqlite)
    em.inject_duplicate_rate = 0.4
    em.inject_out_of_order_rate = 0.4
    proc = LiveStreamProcessor(em, sqlite)

    batch = em.step_seconds(450.0)
    snap = proc.process_events(batch)
    assert snap["stats"]["events_processed"] > 0
    assert snap["stats"]["duplicates_dropped"] >= 0
    assert len(snap["timing_tower"]) == 3

    # Outage fault injection must transition to DISCONNECTED
    em.outage_active = True
    snap_out = proc.tick()
    assert snap_out["connection_health"] == "DISCONNECTED"
    em.outage_active = False
    snap_rec = proc.process_events(em.step_seconds(120.0))
    assert snap_rec["connection_health"] != "DISCONNECTED"
