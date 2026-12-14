from __future__ import annotations

import argparse
import json
import logging
import os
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


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Autonomous Historical Acquisition")
    parser.add_argument("--seasons", nargs="+", type=int, default=[2022, 2023, 2024, 2025, 2026])
    parser.add_argument("--skip-metadata", action="store_true")
    parser.add_argument("--openf1-laps-limit", type=int, default=32, help="Max 2023-2026 races for OpenF1 lap/stint/interval acquisition")
    parser.add_argument("--telemetry-races", nargs="*", help="Explicit season:round pairs for full car_data+location telemetry")
    parser.add_argument("--force", action="store_true", help="Force re-download of explicitly specified telemetry races")
    args = parser.parse_args()

    pipe = HistoricalAcquisitionPipeline()
    of_pipe = OpenF1HistoricalPipeline(sqlite=pipe.sqlite, duck=pipe.duck)
    try:
        if not args.skip_metadata:
            logger.info("Syncing 2022-2026 calendars, race results, and qualifying via Jolpica...")
            meta = pipe.acquire_calendars_and_metadata(args.seasons, include_jolpica_laps=False)
            logger.info("Metadata summary: %s", json.dumps(meta))

        # 2022 lap-level coverage via Jolpica
        for s, rnd in DEFAULT_2022_JOLPICA_LAPS:
            r_rows = pipe.duck.query("SELECT race_name, circuit_id FROM races WHERE season=? AND round_number=?", [s, rnd])
            if r_rows:
                pipe._acquire_jolpica_laps_if_missing(s, rnd, r_rows[0]["race_name"], r_rows[0]["circuit_id"])

        # Map OpenF1 2023-2026 sessions
        logger.info("Mapping OpenF1 2023-2026 sessions...")
        mapped = of_pipe.map_openf1_sessions([y for y in args.seasons if y >= 2023])
        logger.info("Mapped %d OpenF1 Race sessions across 2023-2026.", len(mapped))

        tel_targets = set(DEFAULT_TELEMETRY_RACES)
        if args.telemetry_races:
            tel_targets = {(int(x.split(":")[0]), int(x.split(":")[1])) for x in args.telemetry_races}

        # Select telemetry races + broad chronological sample across 2023-2026 for laps/stints/intervals
        selected_laps = []
        seen_keys = set()
        for item in mapped:
            k = (item["season"], item["round_number"])
            if k in tel_targets:
                selected_laps.append((item, True))
                seen_keys.add(k)

        # Add remaining races spread across 2023-2026 up to limit
        for item in reversed(mapped):
            k = (item["season"], item["round_number"])
            if k in seen_keys:
                continue
            if len(selected_laps) >= args.openf1_laps_limit + len(tel_targets):
                break
            selected_laps.append((item, False))
            seen_keys.add(k)

        # Sort chronologically
        selected_laps.sort(key=lambda x: (x[0]["season"], x[0]["round_number"]))
        logger.info("Acquiring %d OpenF1 races (%d with full car_data+location telemetry)...", len(selected_laps), sum(1 for _, t in selected_laps if t))

        for item, with_tel in selected_laps:
            res = of_pipe.acquire_race(item, include_telemetry=with_tel, force=bool(args.force and with_tel))
            logger.info("OpenF1 %d R%02d (tel=%s) -> %s", item["season"], item["round_number"], with_tel, json.dumps(res))

        # Optional FastF1 if credentials exist
        if os.environ.get("F1_USERNAME") and os.environ.get("F1_PASSWORD"):
            logger.info("F1 credentials detected; FastF1 enrichment also available.")
    finally:
        of_pipe.close()
        pipe.close()


if __name__ == "__main__":
    main()
