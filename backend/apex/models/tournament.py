from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.features import (
    audit_zero_leakage,
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
)
from apex.models.laptime_model import train_laptime_tournament
from apex.models.outcome_model import train_outcome_tournament
from apex.models.overtake_model import train_overtake_tournament

logger = logging.getLogger(__name__)


class PredictionTournamentEngine:
    """Runs zero-leakage audits, trains all model families, enforces release gates, and publishes to model_registry."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def run_all(self) -> Dict[str, Any]:
        laps_df = self.duck.query_df("SELECT * FROM laps WHERE session_code='R' ORDER BY season, round_number, lap_number")
        results_df = self.duck.query_df("SELECT * FROM session_results WHERE session_code='R'")
        if laps_df.empty:
            return {"status": "no_data", "reason": "No historical lap data found."}

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "leakage_audit")
        leakage_res = audit_zero_leakage(laps_df, results_df)
        leakage_ok = bool(leakage_res.get("passed"))
        if not leakage_ok:
            logger.error("LEAKAGE AUDIT FAILED: %s", leakage_res)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "overtake_tournament")
        ovt_ds = build_overtake_dataset(laps_df, results_df)
        ovt_res = train_overtake_tournament(ovt_ds, leakage_ok)
        for m in ovt_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "laptime_tournament")
        lap_ds = build_laptime_dataset(laps_df)
        lap_res = train_laptime_tournament(lap_ds, leakage_ok)
        for m in lap_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat("ml-worker-1", "training", "RUNNING", "outcome_tournament")
        out_ds = build_outcome_dataset(laps_df, results_df)
        out_res = train_outcome_tournament(out_ds, leakage_ok)
        for m in out_res.get("models", []):
            self.sqlite.register_model(m)

        self.sqlite.record_heartbeat(
            "ml-worker-1",
            "training",
            "IDLE",
            None,
            {
                "leakage_audit_passed": leakage_ok,
                "overtake_rows": len(ovt_ds),
                "laptime_rows": len(lap_ds),
                "outcome_rows": len(out_ds),
            },
        )
        return {
            "status": "completed",
            "leakage_audit": leakage_res,
            "overtake": {k: v for k, v in ovt_res.items() if k != "models"},
            "laptime": {k: v for k, v in lap_res.items() if k != "models"},
            "outcome": {k: v for k, v in out_res.items() if k != "models"},
            "registered_models": len(self.sqlite.list_models()),
        }
