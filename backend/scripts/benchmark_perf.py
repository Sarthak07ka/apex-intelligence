from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.config import settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-url", default=None, help="Benchmark running HTTP server e.g. http://127.0.0.1:8000")
    args = parser.parse_args()

    if args.live_url:
        c = httpx.Client(base_url=args.live_url, timeout=30.0)
        get = c.get
        post = c.post
        prefix = "/api/v1"
    else:
        from fastapi.testclient import TestClient
        from apex.api.main import app

        tc = TestClient(app)
        get = tc.get
        post = tc.post
        prefix = "/api/v1"

    t0 = time.perf_counter()
    get(f"{prefix}/overview")
    overview_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    r_races = get(f"{prefix}/races")
    races_ms = (time.perf_counter() - t0) * 1000.0

    tel_races = [r for r in r_races.json().get("races", []) if r.get("has_telemetry")]
    replay_ms = None
    tel_cmp_ms = None
    sim_ms = None
    backtest_cold_ms = None
    backtest_warm_ms = None

    if tel_races:
        s, rnd = tel_races[0]["season"], tel_races[0]["round_number"]
        t0 = time.perf_counter()
        get(f"{prefix}/races/{s}/{rnd}/replay?start_s=600&end_s=900&step_s=1.0")
        replay_ms = (time.perf_counter() - t0) * 1000.0

        detail = get(f"{prefix}/races/{s}/{rnd}").json()
        drvs = [d["driver_code"] for d in detail.get("race_results", [])[:2]]
        if len(drvs) == 2:
            t0 = time.perf_counter()
            get(f"{prefix}/races/{s}/{rnd}/telemetry/compare?drivers={drvs[0]}&drivers={drvs[1]}")
            tel_cmp_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            post(f"{prefix}/strategy/simulate", json={"season": s, "round_number": rnd, "driver_code": drvs[0], "pit_stops": [{"pit_lap": 22, "next_compound": "HARD"}], "n_monte_carlo": 200})
            sim_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        get(f"{prefix}/predictive/backtest?season={s}&round_number={rnd}&lap_number=18")
        backtest_cold_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        get(f"{prefix}/predictive/backtest?season={s}&round_number={rnd}&lap_number=19")
        backtest_warm_ms = (time.perf_counter() - t0) * 1000.0

    storage_bytes = sum(p.stat().st_size for p in [settings.sqlite_path, settings.duckdb_path] if p.exists())
    parquet_bytes = sum(p.stat().st_size for p in (settings.parquet_dir).rglob("*.parquet"))

    report = {
        "api_overview_ms": round(overview_ms, 2),
        "api_races_ms": round(races_ms, 2),
        "api_replay_300s_ms": round(replay_ms, 2) if replay_ms is not None else None,
        "api_telemetry_compare_ms": round(tel_cmp_ms, 2) if tel_cmp_ms is not None else None,
        "strategy_sim_200mc_ms": round(sim_ms, 2) if sim_ms is not None else None,
        "api_backtest_cold_ms": round(backtest_cold_ms, 2) if backtest_cold_ms is not None else None,
        "api_backtest_warm_ms": round(backtest_warm_ms, 2) if backtest_warm_ms is not None else None,
        "sqlite_duckdb_mb": round(storage_bytes / (1024 * 1024), 2),
        "parquet_telemetry_mb": round(parquet_bytes / (1024 * 1024), 2),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
