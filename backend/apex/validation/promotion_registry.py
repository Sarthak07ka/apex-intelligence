"""Evidence-Based Fail-Closed Model Promotion Registry (5-State Append-Only Governance)."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from apex.validation.schemas import (
    DataProvenance, DefectFinding, DefectSeverity, GateCheckResult,
    ModelValidationReport, PromotionState,
)


def decide_promotion_state(
    provenance: str,
    gate_checks: list[GateCheckResult],
    defects: list[DefectFinding],
    sample_size: int,
    race_clusters: int,
    min_samples: int,
    min_race_clusters: int,
    previously_operationally_validated: bool = False,
) -> tuple[PromotionState, str]:
    crit_defects = [d for d in defects if d.severity == DefectSeverity.CRITICAL]
    high_defects = [d for d in defects if d.severity == DefectSeverity.HIGH]
    deterioration_defects = [d for d in defects if d.category == "regulation_era_deterioration" and d.severity in (DefectSeverity.CRITICAL, DefectSeverity.HIGH)]

    if previously_operationally_validated and (deterioration_defects or crit_defects or high_defects):
        reasons = [d.defect_id for d in (deterioration_defects or crit_defects or high_defects)]
        return PromotionState.SUSPENDED_DUE_TO_DETERIORATION, f"Previously OPERATIONALLY_VALIDATED model suspended due to deterioration/defects: {reasons}."

    if crit_defects:
        return PromotionState.FAILED_VALIDATION, f"Failed validation due to {len(crit_defects)} CRITICAL defect(s): {[d.defect_id for d in crit_defects]}."

    if sample_size < min_samples or race_clusters < min_race_clusters:
        return PromotionState.INSUFFICIENT_EVIDENCE, f"Insufficient evidence: n={sample_size} (min {min_samples}), race_clusters={race_clusters} (min {min_race_clusters})."

    if provenance != DataProvenance.OBSERVED.value:
        failed_gates = [g.gate_name for g in gate_checks if not g.passed]
        if failed_gates or high_defects:
            return PromotionState.RESEARCH_ONLY, f"Non-observed provenance='{provenance}' with unmet gates {failed_gates} / high defects {[d.defect_id for d in high_defects]}; capped at RESEARCH_ONLY."
        return PromotionState.RESEARCH_ONLY, f"All verification gates passed on provenance='{provenance}'; strictly capped at RESEARCH_ONLY until validated on attested OBSERVED F1 data."

    failed_gates = [g.gate_name for g in gate_checks if not g.passed]
    if not failed_gates and not high_defects:
        return PromotionState.OPERATIONALLY_VALIDATED, f"All {len(gate_checks)} frozen scientific gates passed on attested OBSERVED data (n={sample_size}, races={race_clusters}) with zero critical/high defects."

    if deterioration_defects:
        return PromotionState.SUSPENDED_DUE_TO_DETERIORATION, f"Suspended due to regulation-era deterioration: {[d.defect_id for d in deterioration_defects]}."

    return PromotionState.RESEARCH_ONLY, f"OBSERVED data passed critical integrity checks but did not satisfy operational gates {failed_gates} / high defects {[d.defect_id for d in high_defects]}; retained as RESEARCH_ONLY."


class ModelPromotionRegistry:
    """Append-only SQLite evidence-backed model promotion registry."""

    DDL = """
    CREATE TABLE IF NOT EXISTS model_validation_registry (
        entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL UNIQUE,
        model_id TEXT NOT NULL,
        model_version TEXT NOT NULL,
        model_family TEXT NOT NULL,
        provenance TEXT NOT NULL,
        criteria_sha256 TEXT NOT NULL,
        promotion_state TEXT NOT NULL,
        sample_size INTEGER NOT NULL,
        race_clusters INTEGER NOT NULL,
        critical_defects INTEGER NOT NULL,
        high_defects INTEGER NOT NULL,
        report_sha256 TEXT NOT NULL,
        rationale TEXT NOT NULL,
        report_json TEXT NOT NULL,
        recorded_at_utc TEXT NOT NULL
    );
    CREATE TRIGGER IF NOT EXISTS trg_registry_no_update BEFORE UPDATE ON model_validation_registry
    BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: registry entries are immutable'); END;
    CREATE TRIGGER IF NOT EXISTS trg_registry_no_delete BEFORE DELETE ON model_validation_registry
    BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: registry entries cannot be deleted'); END;
    """

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(self.db_path)) as c:
            c.executescript(self.DDL)

    def get_latest_state(self, model_id: str) -> str | None:
        with sqlite3.connect(str(self.db_path)) as c:
            row = c.execute("SELECT promotion_state FROM model_validation_registry WHERE model_id = ? ORDER BY entry_id DESC LIMIT 1", (model_id,)).fetchone()
            return str(row[0]) if row else None

    def register_report(self, report: ModelValidationReport) -> dict[str, Any]:
        prev_state = self.get_latest_state(report.model_id)
        final_state = report.recommended_state
        rationale = report.promotion_rationale
        if prev_state == PromotionState.OPERATIONALLY_VALIDATED.value and report.recommended_state != PromotionState.OPERATIONALLY_VALIDATED.value:
            final_state = PromotionState.SUSPENDED_DUE_TO_DETERIORATION.value
            rationale = f"Previously OPERATIONALLY_VALIDATED model transitioned to SUSPENDED_DUE_TO_DETERIORATION: {report.promotion_rationale}"
            report.recommended_state = final_state
            report.promotion_rationale = rationale

        payload = json.dumps(report.to_dict(), sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        n_crit = sum(1 for d in report.defects if d["severity"] == DefectSeverity.CRITICAL.value)
        n_high = sum(1 for d in report.defects if d["severity"] == DefectSeverity.HIGH.value)
        now = datetime.now(timezone.utc).isoformat()

        with sqlite3.connect(str(self.db_path)) as c:
            c.execute(
                """INSERT INTO model_validation_registry(
                    run_id, model_id, model_version, model_family, provenance, criteria_sha256,
                    promotion_state, sample_size, race_clusters, critical_defects, high_defects,
                    report_sha256, rationale, report_json, recorded_at_utc
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    report.run_id, report.model_id, report.model_version, report.model_family,
                    report.provenance, report.criteria_sha256, final_state, report.sample_size,
                    report.race_clusters, n_crit, n_high, digest, rationale, payload, now,
                ),
            )
        return {"run_id": report.run_id, "model_id": report.model_id, "previous_state": prev_state, "new_state": final_state, "report_sha256": digest}

    def list_latest_models(self) -> list[dict[str, Any]]:
        with sqlite3.connect(str(self.db_path)) as c:
            c.row_factory = sqlite3.Row
            rows = c.execute(
                """SELECT r.* FROM model_validation_registry r
                   INNER JOIN (SELECT model_id, MAX(entry_id) AS max_id FROM model_validation_registry GROUP BY model_id) m
                   ON r.model_id = m.model_id AND r.entry_id = m.max_id
                   ORDER BY r.entry_id DESC"""
            ).fetchall()
            return [
                {k: row[k] for k in ("model_id", "model_version", "model_family", "provenance", "criteria_sha256", "promotion_state", "sample_size", "race_clusters", "critical_defects", "high_defects", "report_sha256", "recorded_at_utc")}
                for row in rows
            ]
