from __future__ import annotations

from typing import Any, Dict, Optional

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


class LiveSessionArchiver:
    """Reconciles prospective live/emulated forecasts and archives completed session metrics."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def get_prospective_evaluation_summary(self, mode: Optional[str] = None) -> Dict[str, Any]:
        rows = self.sqlite.list_prospective_forecasts(mode=mode, limit=500)
        scored = [r for r in rows if r["outcome_observed"] and r["brier_score"] is not None]
        avg_brier = round(sum(r["brier_score"] for r in scored) / len(scored), 4) if scored else None
        acc = (
            round(
                sum(
                    1
                    for r in scored
                    if (r["predicted_prob"] >= 0.5 and r["outcome_value"] == 1.0)
                    or (r["predicted_prob"] < 0.5 and r["outcome_value"] == 0.0)
                )
                / len(scored),
                4,
            )
            if scored
            else None
        )
        return {
            "total_logged": len(rows),
            "scored_count": len(scored),
            "pending_count": len(rows) - len(scored),
            "mean_brier_score": avg_brier,
            "threshold_accuracy": acc,
            "recent_forecasts": rows[:50],
        }
