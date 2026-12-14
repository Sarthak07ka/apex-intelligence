from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.processing.pipeline import AnalyticalProcessingPipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def main() -> None:
    pipe = AnalyticalProcessingPipeline()
    res = pipe.run_all()
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
