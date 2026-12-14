from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from apex.config import settings
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.features import (
    OVERTAKE_FEATURE_COLS,
    audit_zero_leakage,
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
    compute_dataset_sha256,
)
from apex.models.laptime_model import train_laptime_tournament
from apex.models.outcome_model import train_outcome_tournament
from apex.models.overtake_model import partition_codex_audit, train_overtake_tournament
from apex.v2_interfaces import RegulationDriftMonitor

logger = logging.getLogger(__name__)


class PredictionTournamentEngine:
    """
    Runs 9-check anti-leakage verification, freezes external Codex audit holdout,
    trains overtake, unconditional lap-time, conditional green lap-time, and outcome suites,
    monitors regulation-era drift, and writes strictly into injected models_dir / registry_dir.
    """

    def __init__(
        self,
        sqlite: Optional[SQLiteStore] = None,
        duck: Optional[DuckStore] = None,
        models_dir: Optional[Path] = None,
        registry_dir: Optional[Path] = None,
    ) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self.models_dir = Path(models_dir or settings.models_dir)
        self.registry_dir = Path(registry_dir or settings.apex_registry_dir)

    def _freeze_codex_audit_manifest(
        self,
        ovt_audit,
        lap_audit,
        out_audit,
        drift_report: Dict[str, Any],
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
            "regulation_era_drift_2022_25_vs_2026": drift_report,
        }
        self.registry_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.registry_dir / "codex_audit_holdout.json"
        out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    def run_all(self) -> Dict[str, Any]:
        laps_df = self.duck.query_df(
            "SELECT * FROM laps WHERE session_code='R' ORDER BY season, round_number, lap_number"
        )
        results_df = self.duck.query_df("SELECT * FROM session_results WHERE session_code='R'")
        races_df = self.duck.query_df("SELECT season, round_number, total_laps FROM races")
        if laps_df.empty:
            return {"status": "no_data", "reason": "No historical lap data found."}

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "nine_check_leakage_audit")
        leakage_res = audit_zero_leakage(laps_df, results_df, races_df)
        leakage_ok = bool(leakage_res.get("passed"))
        if not leakage_ok:
            logger.error("NINE-CHECK LEAKAGE AUDIT FAILED: %s", leakage_res)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "build_datasets_and_audit_quarantine")
        ovt_all = build_overtake_dataset(laps_df, results_df, races_df)
        lap_uncond_all = build_laptime_dataset(laps_df, races_df, mode="unconditional")
        lap_green_all = build_laptime_dataset(laps_df, races_df, mode="conditional_green")
        out_all = build_outcome_dataset(laps_df, results_df, races_df)

        ovt_dev, ovt_audit = partition_codex_audit(ovt_all)
        lap_uncond_dev, lap_audit = partition_codex_audit(lap_uncond_all)
        lap_green_dev, _ = partition_codex_audit(lap_green_all)
        out_dev, out_audit = partition_codex_audit(out_all)

        # Measure regulation-era drift without fitting anything on 2026!
        drift_report = {"status": "INSUFFICIENT_2026_DATA", "max_psi": 0.0, "feature_psi": {}}
        if not ovt_dev.empty and not ovt_audit.empty:
            audit_2026 = ovt_audit[ovt_audit["season"] >= 2026]
            if not audit_2026.empty:
                era_a = {c: ovt_dev[c].to_numpy(dtype=float) for c in ["interval_s", "closing_rate_s", "pace_delta_last_lap_s", "tyre_age_delta"]}
                era_b = {c: audit_2026[c].to_numpy(dtype=float) for c in ["interval_s", "closing_rate_s", "pace_delta_last_lap_s", "tyre_age_delta"]}
                drift_report = RegulationDriftMonitor.audit_feature_drift(era_a, era_b)

        audit_manifest = self._freeze_codex_audit_manifest(ovt_audit, lap_audit, out_audit, drift_report)
        ovt_audit_sha = audit_manifest["sha256_fingerprints"]["overtake"]

        # Clear stale previous model registry entries when retraining cleanly
        with self.sqlite.connection() as conn:
            conn.execute("DELETE FROM model_registry")

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "overtake_tournament")
        ovt_res = train_overtake_tournament(
            ovt_dev if not ovt_dev.empty else ovt_all,
            leakage_ok,
            models_dir=self.models_dir,
            audit_sha256=ovt_audit_sha,
        )
        for m in ovt_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "laptime_unconditional_tournament")
        lap_uncond_res = train_laptime_tournament(
            lap_uncond_dev if not lap_uncond_dev.empty else lap_uncond_all,
            leakage_ok,
            target_name="next_lap_unconditional_ms",
            id_prefix="lap-uncond",
            allow_operational_promotion=True,
            models_dir=self.models_dir,
            audit_sha256=ovt_audit_sha,
        )
        for m in lap_uncond_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "laptime_conditional_green")
        lap_green_res = train_laptime_tournament(
            lap_green_dev if not lap_green_dev.empty else lap_green_all,
            leakage_ok,
            target_name="next_lap_conditional_green_ms",
            id_prefix="lap-green",
            allow_operational_promotion=False,
            models_dir=self.models_dir,
            audit_sha256=ovt_audit_sha,
        )
        for m in lap_green_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "outcome_tournament")
        out_res = train_outcome_tournament(
            out_dev if not out_dev.empty else out_all,
            leakage_ok,
            models_dir=self.models_dir,
            audit_sha256=ovt_audit_sha,
        )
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
                "laptime_uncond_dev_rows": len(lap_uncond_dev),
                "outcome_dev_rows": len(out_dev),
                "codex_audit_races": len(audit_manifest["quarantined_races"]),
            },
        )
        return {
            "status": "completed",
            "leakage_audit": leakage_res,
            "codex_audit_holdout": audit_manifest,
            "overtake": {k: v for k, v in ovt_res.items() if k != "models"},
            "laptime_unconditional": {k: v for k, v in lap_uncond_res.items() if k != "models"},
            "laptime_conditional_green": {k: v for k, v in lap_green_res.items() if k != "models"},
            "outcome": {k: v for k, v in out_res.items() if k != "models"},
            "registered_models": len(self.sqlite.list_models()),
        }
