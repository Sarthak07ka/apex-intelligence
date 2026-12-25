from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.processing.pipeline import AnalyticalProcessingPipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Analytical Historical Processing")
    parser.add_argument("--season", type=int, default=None, help="Restrict processing to a single season")
    parser.add_argument("--allow-partial", action="store_true", help="Exit 0 even if some races fail")
    args = parser.parse_args()

    pipe = AnalyticalProcessingPipeline()
    res = pipe.run_all(season=args.season)
    print(json.dumps(res, indent=2))
    if res.get("races_failed", 0) > 0 and not args.allow_partial:
        sys.exit(1)


if __name__ == "__main__":
    main()
