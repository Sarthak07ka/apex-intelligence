from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from apex.acquisition.codex_bridge import CodexInteroperabilityBridge
from apex.processing.drivers_constructors import DriverConstructorIntelligence
from apex.processing.pipeline import AnalyticalProcessingPipeline


def main() -> None:
    bridge = CodexInteroperabilityBridge()
    snaps = bridge.create_consistent_snapshots()
    analysis_res = bridge.import_analysis_sqlites(include_telemetry=True, overwrite_existing=False)
    default_res = bridge.import_default_project_2024_openf1()
    jolpica_res = bridge.import_jolpica_laps_and_pits(overwrite_existing=False)
    adj_count = bridge.import_corroborated_overtake_references()

    proc = AnalyticalProcessingPipeline(bridge.sqlite, bridge.duck)
    proc_res = proc.run_all()
    print(
        json.dumps(
            {
                "snapshots": snaps,
                "jolpica": jolpica_res,
                "default_project_2024_openf1": default_res,
                "analysis_openf1": analysis_res,
                "adjudicated_refs_imported": adj_count,
                "processing_races_processed": proc_res["races_processed"],
                "processing_driver_profiles": proc_res["driver_profiles"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
