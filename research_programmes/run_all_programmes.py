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

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("apex_research_suite")


def _load_archived_p6() -> Dict[str, Any]:
    """Reuse archived P6 results from bdac65d verbatim to prevent repeated exposure on 2025-12..2025-22."""
    orig_path = REPO_ROOT / "reports" / "research_results_bdac65d_original.json"
    if not orig_path.exists():
        raise FileNotFoundError(
            f"Archived original results missing at {orig_path}; refusing to re-run P6 on already-exposed dev test split."
        )
    orig = json.loads(orig_path.read_text(encoding="utf-8"))
    p6 = dict(orig["programmes"]["P6_regulation_transfer"])
    p6["evaluation_policy"] = "ARCHIVED_NO_REPEAT_EXPOSURE_FROM_bdac65d"
    p6["anti_exposure_note"] = (
        "Reused verbatim from commit bdac65d without re-querying or re-evaluating the previously exposed "
        "2025-12..2025-22 dev test partition (see registry/holdout_evaluation_audit.sqlite & PHASE1_REMEDIATION_LEDGER.md)."
    )
    return p6


def main() -> None:
    sandbox = ReadOnlyDevSandbox()
    fig_dir = REPO_ROOT / "reports" / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    results: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "branch": "research/motorsport-science",
        "base_checkpoint": "a48432104892a91ea26df20aaef97aaa9f5ddd9e",
        "phase1_remediation_base": "bdac65da7b9ebd4ddfa119489ce86a3a97d63a24",
        "data_boundary": "STRICT_PHYSICALLY_ISOLATED_READ_ONLY_90_DEV_RACES (2022-01..2025-22)",
        "sealed_holdout_accessed": False,
        "quarantined_holdout_count": len(sandbox.quarantined_races),
        "p6_repeated_evaluation_blocked": True,
        "programmes": {},
    }

    for key, fn in [
        ("P1_autonomous_discovery", run_programme_1),
        ("P2_overtaking_science", run_programme_2),
        ("P3_driver_performance", run_programme_3),
        ("P4_strategy_intelligence", run_programme_4),
        ("P5_predictive_failure_analysis", run_programme_5),
    ]:
        logger.info("Executing %s ...", key)
        results["programmes"][key] = fn(sandbox, fig_dir)

    logger.info("Preserving P6_regulation_transfer verbatim from archived bdac65d (no repeat exposure)...")
    results["programmes"]["P6_regulation_transfer"] = _load_archived_p6()

    clean = sanitize_nonfinite_json(results)
    out_path = REPO_ROOT / "reports" / "research_results.json"
    out_path.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    logger.info("Completed all 6 APEX Advanced Motorsport Research programmes -> %s", out_path)


if __name__ == "__main__":
    main()
