from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from apex.api.main import app
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.simulation.strategy_engine import StrategySimulator


def main() -> None:
    duck = DuckStore()
    sqlite = SQLiteStore()
    client = TestClient(app)

    t0 = time.perf_counter()
    r_ov = client.get("/api/v1/overview")
    overview_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    r_races = client.get("/api/v1/races")
    races_ms = (time.perf_counter() - t0) * 1000.0

    # Find a telemetry race for replay/telemetry benchmarks
    tel_races = [r for r in r_races.json().get("races", []) if r.get("has_telemetry")]
    replay_ms = None
    tel_cmp_ms = None
    sim_ms = None
    backtest_ms = None

    if tel_races:
        s, rnd = tel_races[0]["season"], tel_races[0]["round_number"]
        t0 = time.perf_counter()
        client.get(f"/api/v1/races/{s}/{rnd}/replay?start_s=600&end_s=900&step_s=1.0")
        replay_ms = (time.perf_counter() - t0) * 1000.0

        detail = client.get(f"/api/v1/races/{s}/{rnd}").json()
        drvs = [d["driver_code"] for d in detail.get("race_results", [])[:2]]
        if len(drvs) == 2:
            t0 = time.perf_counter()
            client.get(f"/api/v1/races/{s}/{rnd}/telemetry/compare?drivers={drvs[0]}&drivers={drvs[1]}")
            tel_cmp_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            StrategySimulator(duck).simulate_race_strategy(s, rnd, drvs[0], [{"pit_lap": 22, "next_compound": "HARD"}], n_monte_carlo=200)
            sim_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        client.get(f"/api/v1/predictive/backtest?season={s}&round_number={rnd}&lap_number=18")
        backtest_ms = (time.perf_counter() - t0) * 1000.0

    storage_bytes = 0
    for p in (sqlite.db_path, duck.db_path):
        if p.exists():
            storage_bytes += p.stat().st_size
    parquet_bytes = sum(p.stat().st_size for p in duck.parquet_dir.rglob("*.parquet"))

    report = {
        "api_overview_ms": round(overview_ms, 2),
        "api_races_ms": round(races_ms, 2),
        "api_replay_300s_ms": round(replay_ms, 2) if replay_ms is not None else None,
        "api_telemetry_compare_ms": round(tel_cmp_ms, 2) if tel_cmp_ms is not None else None,
        "strategy_sim_200mc_ms": round(sim_ms, 2) if sim_ms is not None else None,
        "api_backtest_lap_ms": round(backtest_ms, 2) if backtest_ms is not None else None,
        "sqlite_duckdb_mb": round(storage_bytes / (1024 * 1024), 2),
        "parquet_telemetry_mb": round(parquet_bytes / (1024 * 1024), 2),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
