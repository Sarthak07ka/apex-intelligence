from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline
from apex.acquisition.pipeline import HistoricalAcquisitionPipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("acquire_historical")

# Flagship multi-season telemetry corpus (2023-2026) across diverse circuit archetypes
DEFAULT_TELEMETRY_RACES: List[Tuple[int, int]] = [
    (2023, 15),  # Singapore (street / high-downforce)
    (2024, 12),  # Silverstone (high-speed aero)
    (2025, 1),   # 2025 Opener
    (2026, 1),   # 2026 Active-Aero Opener
]

# 2022 races for Jolpica lap-level coverage (pre-OpenF1)
DEFAULT_2022_JOLPICA_LAPS: List[Tuple[int, int]] = [
    (2022, 1),
    (2022, 10),
    (2022, 14),
    (2022, 21),
]


def parse_race_ref(value: str) -> Tuple[int, int]:
    try:
        season, round_number = map(int, value.split(":"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use season:round, for example 2024:12.") from exc
    if season < 1950 or round_number < 1:
        raise argparse.ArgumentTypeError("Use a valid season and positive round.")
    return season, round_number


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Autonomous Historical Acquisition")
    parser.add_argument("--seasons", nargs="+", type=int, default=[2022, 2023, 2024, 2025, 2026])
    parser.add_argument("--skip-metadata", action="store_true")
    parser.add_argument("--skip-jolpica-laps", action="store_true", help="Skip Jolpica lap requests")
    parser.add_argument("--all-2022-laps", action="store_true", help="Import lap timing for every completed 2022 race")
    parser.add_argument("--skip-openf1", action="store_true", help="Skip OpenF1 session mapping and telemetry")
    parser.add_argument("--openf1-laps-limit", type=int, default=32, help="Max 2023-2026 races for OpenF1 lap/stint/interval acquisition")
    parser.add_argument("--openf1-races", nargs="+", type=parse_race_ref, help="Limit lap acquisition to these season:round pairs")
    parser.add_argument("--telemetry-races", nargs="*", type=parse_race_ref, help="OpenF1 season:round pairs for full car and position telemetry")
    parser.add_argument("--fastf1-races", nargs="*", type=parse_race_ref, default=[], help="FastF1 season:round pairs for full telemetry")
    parser.add_argument("--fastf1-lap-seasons", nargs="+", type=int, default=[], help="Import FastF1 lap timing for all completed races in these seasons")
    parser.add_argument("--force", action="store_true", help="Force re-download of explicitly specified telemetry races")
    parser.add_argument("--allow-partial", action="store_true", help="Exit 0 even if some tasks fail")
    args = parser.parse_args()

    pipe = HistoricalAcquisitionPipeline()
    of_pipe = OpenF1HistoricalPipeline(sqlite=pipe.sqlite, duck=pipe.duck)
    failed_count = 0
    try:
        reclaimed = pipe.tracker.reclaim_stale_running()
        if reclaimed:
            logger.info("Reclaimed %d stale RUNNING manifest leases.", reclaimed)

        if not args.skip_metadata:
            logger.info("Syncing calendars, race results, and qualifying via Jolpica for %s", args.seasons)
            meta = pipe.acquire_calendars_and_metadata(args.seasons, include_jolpica_laps=False)
            failed_count += len(meta.get("failed_calendars") or [])
            logger.info("Metadata summary: %s", json.dumps(meta))

        # 2022 lap-level coverage via Jolpica
        if 2022 in args.seasons and not args.skip_jolpica_laps:
            targets = pipe.duck.query(
                "SELECT season, round_number, race_name, circuit_id FROM races WHERE season=2022 AND status='COMPLETED' ORDER BY round_number"
            )
            for race in targets:
                key = race["season"], race["round_number"]
                if args.all_2022_laps or key in DEFAULT_2022_JOLPICA_LAPS:
                    pipe._acquire_jolpica_laps_if_missing(*key, race["race_name"], race["circuit_id"])

        openf1_seasons = [year for year in args.seasons if year >= 2023]
        mapped = of_pipe.map_openf1_sessions(openf1_seasons) if openf1_seasons and not args.skip_openf1 else []
        logger.info("Mapped %d OpenF1 race sessions.", len(mapped))

        tel_targets = set(DEFAULT_TELEMETRY_RACES)
        if args.telemetry_races is not None:
            tel_targets = set(args.telemetry_races)

        if args.openf1_races is not None:
            requested = set(args.openf1_races)
            mapped = [item for item in mapped if (item["season"], item["round_number"]) in requested]

        # Select telemetry races and a broad sample for laps, stints and intervals.
        selected_laps = []
        seen_keys = set()
        for item in mapped:
            k = (item["season"], item["round_number"])
            if k in tel_targets:
                selected_laps.append((item, True))
                seen_keys.add(k)

        # Cap lap-only acquisitions independently from selected telemetry races.
        max_sessions = len(selected_laps) + max(0, args.openf1_laps_limit)
        for item in reversed(mapped):
            k = (item["season"], item["round_number"])
            if k in seen_keys:
                continue
            if args.openf1_races is None and len(selected_laps) >= max_sessions:
                break
            selected_laps.append((item, False))
            seen_keys.add(k)

        # Seed lap timing in each season before heavier telemetry sessions.
        selected_laps.sort(key=lambda x: (x[1], x[0]["round_number"], x[0]["season"]))
        logger.info("Acquiring %d OpenF1 races (%d with full car_data+location telemetry)...", len(selected_laps), sum(1 for _, t in selected_laps if t))

        for item, with_tel in selected_laps:
            res = of_pipe.acquire_race(item, include_telemetry=with_tel, force=bool(args.force and with_tel))
            if res.get("status") == "failed":
                failed_count += 1
            logger.info("OpenF1 %d R%02d (tel=%s) -> %s", item["season"], item["round_number"], with_tel, json.dumps(res))

        fastf1_full = set(args.fastf1_races)
        fastf1_targets = fastf1_full.copy()
        for season in args.fastf1_lap_seasons:
            fastf1_targets.update(
                (row["season"], row["round_number"])
                for row in pipe.duck.query(
                    "SELECT season, round_number FROM races WHERE season=? AND status='COMPLETED'", [season]
                )
            )
        for season, round_number in sorted(fastf1_targets):
            full = (season, round_number) in fastf1_full
            result = pipe.acquire_fastf1_race(season, round_number, "R", load_telemetry=full, force=args.force)
            if result.get("status") == "failed":
                failed_count += 1
            logger.info("FastF1 %d R%02d (tel=%s) -> %s", season, round_number, full, json.dumps(result))
    finally:
        of_pipe.close()
        pipe.close()

    if failed_count > 0 and not args.allow_partial:
        logger.error("Acquisition finished with %d failed task(s); exiting non-zero (use --allow-partial to override).", failed_count)
        sys.exit(1)


if __name__ == "__main__":
    main()
