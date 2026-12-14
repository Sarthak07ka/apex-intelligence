from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from apex.config import ROOT_DIR
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.features import (
    audit_zero_leakage,
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
    compute_dataset_sha256,
)
from apex.models.laptime_model import train_laptime_tournament
from apex.models.outcome_model import train_outcome_tournament
from apex.models.overtake_model import partition_codex_audit, train_overtake_tournament

logger = logging.getLogger(__name__)


class PredictionTournamentEngine:
    """
    Runs zero-leakage audits, isolates immutable Codex external audit holdout races,
    trains all model families with strict Val-only selection & calibration,
    enforces release gates, and publishes to model_registry.
    """

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def _freeze_codex_audit_manifest(
        self,
        ovt_audit,
        lap_audit,
        out_audit,
    ) -> Dict[str, Any]:
        races_list = sorted(
            set(ovt_audit.get("race_key", []).tolist() if not ovt_audit.empty else [])
            | set(lap_audit.get("race_key", []).tolist() if not lap_audit.empty else [])
            | set(out_audit.get("race_key", []).tolist() if not out_audit.empty else [])
        )
        manifest = {
            "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": "UNTOUCHED_EXTERNAL_CODEX_AUDIT",
            "policy": "Excluded strictly from train, hyperparameter tuning, calibration, and internal holdout winner selection.",
            "quarantined_races": races_list,
            "row_counts": {
                "overtake_rows": int(len(ovt_audit)),
                "laptime_rows": int(len(lap_audit)),
                "outcome_rows": int(len(out_audit)),
            },
            "sha256_fingerprints": {
                "overtake": compute_dataset_sha256(ovt_audit),
                "laptime": compute_dataset_sha256(lap_audit),
                "outcome": compute_dataset_sha256(out_audit),
            },
        }
        reg_dir = ROOT_DIR / "registry"
        reg_dir.mkdir(parents=True, exist_ok=True)
        out_path = reg_dir / "codex_audit_holdout.json"
        out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    def run_all(self) -> Dict[str, Any]:
        laps_df = self.duck.query_df(
            "SELECT * FROM laps WHERE session_code='R' ORDER BY season, round_number, lap_number"
        )
        results_df = self.duck.query_df("SELECT * FROM session_results WHERE session_code='R'")
        if laps_df.empty:
            return {"status": "no_data", "reason": "No historical lap data found."}

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "leakage_audit")
        leakage_res = audit_zero_leakage(laps_df, results_df)
        leakage_ok = bool(leakage_res.get("passed"))
        if not leakage_ok:
            logger.error("LEAKAGE AUDIT FAILED: %s", leakage_res)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "build_datasets_and_audit_quarantine")
        ovt_all = build_overtake_dataset(laps_df, results_df)
        lap_all = build_laptime_dataset(laps_df)
        out_all = build_outcome_dataset(laps_df, results_df)

        ovt_dev, ovt_audit = partition_codex_audit(ovt_all)
        lap_dev, lap_audit = partition_codex_audit(lap_all)
        out_dev, out_audit = partition_codex_audit(out_all)
        audit_manifest = self._freeze_codex_audit_manifest(ovt_audit, lap_audit, out_audit)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "overtake_tournament")
        ovt_res = train_overtake_tournament(ovt_dev if not ovt_dev.empty else ovt_all, leakage_ok)
        for m in ovt_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "laptime_tournament")
        lap_res = train_laptime_tournament(lap_dev if not lap_dev.empty else lap_all, leakage_ok)
        for m in lap_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "outcome_tournament")
        out_res = train_outcome_tournament(out_dev if not out_dev.empty else out_all, leakage_ok)
        for m in out_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat(
            "ml-worker-1",
            "training",
            "IDLE",
            None,
            {
                "leakage_audit_passed": leakage_ok,
                "overtake_dev_rows": len(ovt_dev),
                "laptime_dev_rows": len(lap_dev),
                "outcome_dev_rows": len(out_dev),
                "codex_audit_races": len(audit_manifest["quarantined_races"]),
            },
        )
        return {
            "status": "completed",
            "leakage_audit": leakage_res,
            "codex_audit_holdout": audit_manifest,
            "overtake": {k: v for k, v in ovt_res.items() if k != "models"},
            "laptime": {k: v for k, v in lap_res.items() if k != "models"},
            "outcome": {k: v for k, v in out_res.items() if k != "models"},
            "registered_models": len(self.sqlite.list_models()),
        }
