from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.codex_bridge import CodexInteroperabilityBridge
from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline
from apex.acquisition.pipeline import HistoricalAcquisitionPipeline, estimate_prerace_scheduled_laps

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("expand_historical")


def fix_prerace_scheduled_laps(pipe: HistoricalAcquisitionPipeline) -> int:
    races = pipe.duck.query("SELECT * FROM races ORDER BY season, round_number")
    updated = 0
    import pandas as pd
    rows = []
    for r in races:
        cid = str(r["circuit_id"])
        sched = estimate_prerace_scheduled_laps(cid, pipe.sqlite)
        if sched is not None and r.get("total_laps") != sched:
            nr = dict(r)
            nr["total_laps"] = int(sched)
            rows.append(nr)
            updated += 1
    if rows:
        pipe.duck.upsert_df("races", pd.DataFrame(rows))
    return updated


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Deterministic Historical Coverage Expansion")
    parser.add_argument("--skip-codex", action="store_true")
    parser.add_argument("--skip-openf1", action="store_true")
    parser.add_argument("--skip-2022-fastf1", action="store_true")
    parser.add_argument("--telemetry-limit", type=int, default=12, help="Max missing 2023-2025 races to download full telemetry for in this run")
    args = parser.parse_args()

    pipe = HistoricalAcquisitionPipeline()
    of_pipe = OpenF1HistoricalPipeline(sqlite=pipe.sqlite, duck=pipe.duck)
    try:
        # 1. Import any newly finished Codex read-only 2024 analysis SQLites
        if not args.skip_codex:
            bridge = CodexInteroperabilityBridge(sqlite=pipe.sqlite, duck=pipe.duck)
            bridge_res = bridge.import_analysis_sqlites(include_telemetry=True, overwrite_existing=False)
            logger.info("Codex snapshot telemetry expansion: %s", json.dumps({k: v for k, v in bridge_res.items() if k != "skipped_existing"}))

        # 2. Repair pre-race scheduled lap counts strictly from pre-race circuit distances
        fixed_sched = fix_prerace_scheduled_laps(pipe)
        logger.info("Verified pre-race scheduled total_laps updated for %d races.", fixed_sched)

        existing_laps_cnt = {
            (int(r["season"]), int(r["round_number"])): (int(r["cnt"]), int(r["comp_cnt"]))
            for r in pipe.duck.query(
                "SELECT season, round_number, COUNT(*) AS cnt, SUM(CASE WHEN compound IS NOT NULL AND compound != 'UNKNOWN' THEN 1 ELSE 0 END) AS comp_cnt FROM laps WHERE session_code='R' GROUP BY season, round_number"
            )
        }

        if not args.skip_openf1:
            # 3. Acquire missing 2023-2025 laps/sectors/stints/intervals/rc/weather from OpenF1
            # (Strictly avoid overwriting 2025-23..2026-08 holdout laps already indexed unless missing)
            mapped = of_pipe.map_openf1_sessions([2023, 2024, 2025])
            missing_lap_targets = []
            for item in mapped:
                s, r = item["season"], item["round_number"]
                if s == 2025 and r >= 23:
                    continue  # Leave codex_audit_holdout untouched
                cnt, comp_cnt = existing_laps_cnt.get((s, r), (0, 0))
                if cnt == 0 or (s >= 2023 and comp_cnt == 0):
                    missing_lap_targets.append(item)

            logger.info("OpenF1 lap/stint/weather targets (%d races): %s", len(missing_lap_targets), [(x["season"], x["round_number"]) for x in missing_lap_targets])
            for item in missing_lap_targets:
                res = of_pipe.acquire_race(item, include_telemetry=False, force=True)
                logger.info("OpenF1 laps %d R%02d -> %s", item["season"], item["round_number"], json.dumps(res))
                time.sleep(0.35)

            # 4. Acquire full car+location telemetry Parquet for missing 2023-2025 races
            tel_targets = []
            for item in mapped:
                s, r = item["season"], item["round_number"]
                if s == 2025 and r >= 23:
                    continue
                if not pipe.duck.telemetry_path(s, r, "R").exists():
                    tel_targets.append(item)

            tel_targets.sort(key=lambda x: (x["season"], x["round_number"]))
            if args.telemetry_limit >= 0:
                tel_targets = tel_targets[: args.telemetry_limit]

            logger.info("OpenF1 full telemetry targets (%d races): %s", len(tel_targets), [(x["season"], x["round_number"]) for x in tel_targets])
            for item in tel_targets:
                res = of_pipe.acquire_race(item, include_telemetry=True, force=True)
                logger.info("OpenF1 telemetry %d R%02d -> %s", item["season"], item["round_number"], json.dumps(res))
                time.sleep(0.5)

        # 5. Enrich 2022 rounds lacking compounds/sectors/race_control/weather via FastF1
        if not args.skip_2022_fastf1:
            for rnd in range(1, 23):
                _, comp_cnt = existing_laps_cnt.get((2022, rnd), (0, 0))
                if comp_cnt > 0:
                    continue
                res = pipe.acquire_fastf1_race(2022, rnd, "R", load_telemetry=False, force=False)
                logger.info("FastF1 2022 R%02d -> %s", rnd, json.dumps(res))

        # Re-run scheduled laps check in case FastF1/OpenF1 touched circuit geometry
        fixed_after = fix_prerace_scheduled_laps(pipe)
        if fixed_after:
            logger.info("Post-enrichment scheduled total_laps updated for %d races.", fixed_after)
    finally:
        of_pipe.close()
        pipe.close()


if __name__ == "__main__":
    main()
