from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.research.statistical_studies import ResearchPublicationEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Reproducible Research Runner")
    parser.add_argument("--study", default=None, help="Optional finding_id filter e.g. RES-001")
    args = parser.parse_args()

    eng = ResearchPublicationEngine()
    studies = eng.run_all_studies()
    if args.study:
        studies = [s for s in studies if s["finding_id"] == args.study]
    print(json.dumps([{"finding_id": s["finding_id"], "status": s["validation_status"], "n": s["sample_size"], "summary": s["executive_summary"]} for s in studies], indent=2))


if __name__ == "__main__":
    main()
