from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline
from apex.acquisition.pipeline import HistoricalAcquisitionPipeline, estimate_prerace_scheduled_laps

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("expand_all_telemetry")


def repair_missing_results(pipe: HistoricalAcquisitionPipeline) -> int:
    missing = pipe.duck.query(
        """
        SELECT r.season, r.round_number, r.race_name, r.circuit_id
        FROM races r
        LEFT JOIN session_results sr
          ON r.season = sr.season AND r.round_number = sr.round_number AND sr.session_code = 'R'
        WHERE r.status = 'COMPLETED'
        GROUP BY r.season, r.round_number, r.race_name, r.circuit_id
        HAVING COUNT(sr.driver_code) = 0
        ORDER BY r.season, r.round_number
        """
    )
    fixed = 0
    for r in missing:
        s, rnd, rname, cid = int(r["season"]), int(r["round_number"]), str(r["race_name"]), str(r["circuit_id"])
        raw = pipe.jolpica.fetch_race_results(s, rnd)
        if not raw:
            continue
        rows = []
        for item in raw:
            drv = item.get("Driver", {}) or {}
            con = item.get("Constructor", {}) or {}
            code = str(drv.get("code") or drv.get("driverId", "UNK")[:3]).upper()
            p_txt = item.get("position")
            g_txt = item.get("grid")
            rows.append(
                {
                    "season": s,
                    "round_number": rnd,
                    "session_code": "R",
                    "driver_code": code,
                    "driver_number": int(item["number"]) if str(item.get("number") or "").isdigit() else None,
                    "driver_name": f"{drv.get('givenName', '')} {drv.get('familyName', '')}".strip() or code,
                    "constructor_id": str(con.get("constructorId") or "unknown"),
                    "constructor_name": str(con.get("name") or "Unknown"),
                    "grid_position": int(g_txt) if str(g_txt or "").isdigit() and int(g_txt) > 0 else None,
                    "position": int(p_txt) if str(p_txt or "").isdigit() else None,
                    "status": str(item.get("status") or "Unknown"),
                    "points": float(item.get("points") or 0.0),
                    "laps_completed": int(item["laps"]) if str(item.get("laps") or "").isdigit() else None,
                    "time_text": (item.get("Time") or {}).get("time"),
                    "q1_ms": None,
                    "q2_ms": None,
                    "q3_ms": None,
                    "fastest_lap_rank": int((item.get("FastestLap") or {}).get("rank"))
                    if str((item.get("FastestLap") or {}).get("rank") or "").isdigit()
                    else None,
                    "source": "jolpica",
                }
            )
        if rows:
            pipe.duck.upsert_df(
                "session_results",
                pd.DataFrame(rows),
                delete_where="season=? AND round_number=? AND session_code='R'",
                params=[s, rnd],
            )
            pipe.sqlite.upsert_coverage(
                s, rnd, rname, cid, "R", "results", "AVAILABLE", len(rows), 20, len(rows), None, "FULLY_SUPPORTED", "jolpica"
            )
            logger.info("Repaired missing results %d R%02d (%s): %d rows", s, rnd, rname, len(rows))
            fixed += 1
    return fixed


def repair_prerace_total_laps(pipe: HistoricalAcquisitionPipeline) -> int:
    races = pipe.duck.query("SELECT * FROM races ORDER BY season, round_number")
    rows = []
    for r in races:
        sched = estimate_prerace_scheduled_laps(str(r["circuit_id"]), pipe.sqlite)
        if sched is not None and r.get("total_laps") != sched:
            nr = dict(r)
            nr["total_laps"] = int(sched)
            rows.append(nr)
    if rows:
        pipe.duck.upsert_df("races", pd.DataFrame(rows))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Full 2022-2026 Historical Telemetry & Session Expansion")
    parser.add_argument("--phase", choices=["core", "openf1_tel", "all"], default="core")
    parser.add_argument("--telemetry-limit", type=int, default=-1, help="Optional limit on OpenF1 telemetry races")
    parser.add_argument("--seasons", default="2025,2026", help="Comma-separated OpenF1 telemetry seasons")
    args = parser.parse_args()

    seasons = [int(x.strip()) for x in args.seasons.split(",") if x.strip()]
    pipe = HistoricalAcquisitionPipeline()
    of_pipe = OpenF1HistoricalPipeline(sqlite=pipe.sqlite, duck=pipe.duck)
    try:
        fixed_res = repair_missing_results(pipe)
        logger.info("Repaired missing results races: %d", fixed_res)

        if args.phase in ("core", "all"):
            # 1. FastF1 2022 full telemetry + geometry for all missing rounds
            for rnd in range(1, 23):
                if pipe.duck.telemetry_path(2022, rnd, "R").exists():
                    continue
                res = pipe.acquire_fastf1_race(2022, rnd, "R", load_telemetry=True, force=True)
                logger.info("FastF1 2022 full telemetry R%02d -> %s", rnd, json.dumps(res))

            # 2. OpenF1 2026 missing laps/stints/pit/RC/weather (match completed 2026 rounds accurately by date)
            existing_laps = {
                (int(r["season"]), int(r["round_number"]))
                for r in pipe.duck.query("SELECT DISTINCT season, round_number FROM laps WHERE session_code='R'")
            }
            mapped_2026 = of_pipe.map_openf1_sessions([2026])
            for item in mapped_2026:
                s, r = item["season"], item["round_number"]
                if (s, r) not in existing_laps:
                    res = of_pipe.acquire_race(item, include_telemetry=False, force=True)
                    logger.info("OpenF1 laps %d R%02d -> %s", s, r, json.dumps(res))
                    time.sleep(0.35)

        if args.phase in ("openf1_tel", "all"):
            mapped = of_pipe.map_openf1_sessions(seasons)
            tel_targets = [
                item
                for item in mapped
                if not pipe.duck.telemetry_path(item["season"], item["round_number"], "R").exists()
            ]
            tel_targets.sort(key=lambda x: (x["season"], x["round_number"]))
            if args.telemetry_limit >= 0:
                tel_targets = tel_targets[: args.telemetry_limit]
            logger.info("OpenF1 remaining telemetry targets (%d races): %s", len(tel_targets), [(x["season"], x["round_number"]) for x in tel_targets])
            for item in tel_targets:
                res = of_pipe.acquire_race(item, include_telemetry=True, force=True)
                logger.info("OpenF1 telemetry %d R%02d -> %s", item["season"], item["round_number"], json.dumps(res))
                time.sleep(0.4)

        upd = repair_prerace_total_laps(pipe)
        logger.info("Verified pre-race scheduled total_laps updated: %d races.", upd)
    finally:
        of_pipe.close()
        pipe.close()


if __name__ == "__main__":
    main()
