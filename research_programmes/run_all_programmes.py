from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from apex.api.deps import sanitize_nonfinite_json
from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_programmes.p1_autonomous_discovery import run_programme_1
from research_programmes.p2_overtaking_science import run_programme_2
from research_programmes.p3_driver_performance import run_programme_3
from research_programmes.p4_strategy_intelligence import run_programme_4
from research_programmes.p5_predictive_failure_analysis import run_programme_5
from research_programmes.p6_regulation_transfer import run_programme_6

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("apex_research_suite")


def main() -> None:
    sandbox = ReadOnlyDevSandbox()
    fig_dir = REPO_ROOT / "reports" / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    results: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "branch": "research/motorsport-science",
        "base_checkpoint": "a48432104892a91ea26df20aaef97aaa9f5ddd9e",
        "data_boundary": "STRICT_READ_ONLY_90_DEV_RACES (2022-01..2025-22)",
        "sealed_holdout_accessed": False,
        "quarantined_holdout_count": len(sandbox.quarantined_races),
        "programmes": {},
    }

    for key, fn in [
        ("P1_autonomous_discovery", run_programme_1),
        ("P2_overtaking_science", run_programme_2),
        ("P3_driver_performance", run_programme_3),
        ("P4_strategy_intelligence", run_programme_4),
        ("P5_predictive_failure_analysis", run_programme_5),
        ("P6_regulation_transfer", run_programme_6),
    ]:
        logger.info("Executing %s ...", key)
        results["programmes"][key] = fn(sandbox, fig_dir)

    clean = sanitize_nonfinite_json(results)
    out_path = REPO_ROOT / "reports" / "research_results.json"
    out_path.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    logger.info("Completed all 6 APEX Advanced Motorsport Research programmes -> %s", out_path)


if __name__ == "__main__":
    main()
