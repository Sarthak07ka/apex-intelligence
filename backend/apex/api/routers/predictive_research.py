from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

import hashlib
import json
from pathlib import Path

from apex.api.deps import get_duck, get_sqlite, sanitize_nonfinite_json
from apex.config import settings
from apex.contracts import INTEGRATION_CONTRACT_REGISTRY
from apex.live.archiver import LiveSessionArchiver
from apex.models.backtester import HistoricalBacktester
from apex.research.copilot import ResearchCopilotEngine
from apex.research.evidence_graph import EvidenceGraphEngine
from apex.research.query_builder import ResearchQueryBuilder
from apex.v2_interfaces import v2_registry

router = APIRouter(prefix="/api/v1", tags=["predictive-research-observatory"])


class ResearchQueryRequest(BaseModel):
    dataset: str = Field(default="encounters", pattern="^(encounters|overtakes|incidents)$")
    season: Optional[int] = None
    circuit_id: Optional[str] = None
    driver: Optional[str] = None
    constructor_id: Optional[str] = None
    compound: Optional[str] = None
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    limit: int = Field(default=100, ge=1, le=500)


class CopilotRequest(BaseModel):
    question: str = Field(min_length=3, max_length=600)
    context: Dict[str, Any] = Field(default_factory=dict)


class WorkspaceSaveRequest(BaseModel):
    workspace_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    config: Dict[str, Any] = Field(default_factory=dict)


@router.get("/predictive/models")
def list_models(target: Optional[str] = None) -> dict:
    sqlite = get_sqlite()
    models = sqlite.list_models(target=target)
    provenance_path = settings.apex_registry_dir / "model_provenance_report.json"
    try:
        provenance_rows = json.loads(provenance_path.read_text(encoding="utf-8")).get("artifacts", [])
        provenance_by_name = {Path(row["file"]).name: row for row in provenance_rows}
    except (OSError, ValueError, KeyError, TypeError):
        provenance_by_name = {}
    readiness_path = settings.apex_registry_dir / "model_readiness.json"
    try:
        readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
        readiness_by_target = readiness["targets"]
        if not isinstance(readiness_by_target, dict):
            readiness_by_target = {}
    except (OSError, ValueError, KeyError, TypeError):
        readiness_by_target = {}
    verified_models = []
    for m in models:
        entry = dict(m)
        art_p = Path(str(entry.get("artifact_path") or "")) if entry.get("artifact_path") else None
        prov_ok = False
        art_sha = None
        if art_p is not None and art_p.exists() and art_p.is_file():
            try:
                digest = hashlib.sha256()
                with art_p.open("rb") as artifact:
                    for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                        digest.update(chunk)
                art_sha = digest.hexdigest()
                proof = provenance_by_name.get(art_p.name, {})
                prov = proof.get("provenance", {})
                prov_ok = bool(
                    proof.get("sha256") == art_sha
                    and prov.get("model_id") == entry.get("model_id")
                    and prov.get("dataset_sha256")
                    and prov.get("codex_audit_excluded") is True
                )
                if prov_ok:
                    entry["embedded_provenance"] = prov
            except (OSError, ValueError, TypeError):
                prov_ok = False
        entry["provenance_verified"] = prov_ok
        entry["artifact_sha256"] = art_sha
        if entry.get("stage") == "OPERATIONAL" and not prov_ok:
            entry["effective_stage"] = "UNVERIFIED_PROVENANCE"
        else:
            entry["effective_stage"] = entry.get("stage")
        target_readiness = readiness_by_target.get(str(entry.get("target")))
        release_state = target_readiness.get("status") if isinstance(target_readiness, dict) else None
        # Preserve the recorded stage above for audit. Even an OPERATIONAL
        # label is insufficient while both execution paths fail closed.
        if release_state not in ("RESEARCH_ONLY", "FAILED_VALIDATION", "INSUFFICIENT_EVIDENCE"):
            release_state = "INSUFFICIENT_EVIDENCE"
        entry["release_readiness"] = release_state
        if entry.get("stage") != "BASELINE":
            entry["effective_stage"] = (
                "FAILED_VALIDATION" if release_state == "FAILED_VALIDATION"
                else release_state if prov_ok
                else "UNVERIFIED_PROVENANCE"
            )
        verified_models.append(entry)
    return sanitize_nonfinite_json({"count": len(verified_models), "models": verified_models})


@router.get("/predictive/backtest")
def run_backtest(
    season: int,
    round_number: int,
    lap_number: int = Query(15, ge=3, le=85),
    freeze_record: bool = False,
) -> dict:
    bt = HistoricalBacktester(get_sqlite(), get_duck())
    res = bt.run_lap_backtest(season, round_number, lap_number, freeze_record=freeze_record)
    return sanitize_nonfinite_json(res)


@router.get("/predictive/prospective")
def get_prospective_evaluation(mode: Optional[str] = None) -> dict:
    arch = LiveSessionArchiver(get_sqlite(), get_duck())
    return arch.get_prospective_evaluation_summary(mode=mode)


@router.get("/research/findings")
def list_research_findings(category: Optional[str] = None) -> dict:
    sqlite = get_sqlite()
    findings = sqlite.list_research_findings(category=category)
    return {"count": len(findings), "findings": findings}


@router.get("/research/findings/{finding_id}/graph")
def get_evidence_graph(finding_id: str) -> dict:
    eng = EvidenceGraphEngine(get_sqlite(), get_duck())
    res = eng.build_finding_graph(finding_id)
    if not res["found"]:
        raise HTTPException(status_code=404, detail="Research finding not found")
    return res


@router.post("/research/query")
def execute_custom_research(req: ResearchQueryRequest) -> dict:
    qb = ResearchQueryBuilder(get_duck())
    return qb.execute_query(**req.model_dump())


@router.post("/research/copilot")
def ask_copilot(req: CopilotRequest) -> dict:
    cp = ResearchCopilotEngine(get_sqlite(), get_duck())
    return cp.ask(req.question, req.context)


@router.get("/observatory/status")
def get_observatory_status() -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    manifest = sqlite.list_manifest()
    completed = sum(1 for m in manifest if m["status"] == "COMPLETED")
    failed = [m for m in manifest if m["status"] == "FAILED"]
    running = [m for m in manifest if m["status"] == "RUNNING"]

    storage_bytes = 0
    for p in (sqlite.db_path, duck.db_path):
        if p.exists():
            storage_bytes += p.stat().st_size
    parquet_files = list(duck.parquet_dir.rglob("*.parquet"))
    storage_bytes += sum(p.stat().st_size for p in parquet_files)

    return {
        "workers": sqlite.list_workers(),
        "manifest_summary": {
            "total_tasks": len(manifest),
            "completed": completed,
            "failed": len(failed),
            "running": len(running),
            "failed_tasks": failed[:20],
        },
        "storage": {
            "total_mb": round(storage_bytes / (1024 * 1024), 2),
            "parquet_files": len(parquet_files),
        },
        "models_count": len(sqlite.list_models()),
        "research_count": len(sqlite.list_research_findings()),
    }


@router.get("/observatory/coverage")
def get_data_coverage(season: Optional[int] = None) -> dict:
    sqlite = get_sqlite()
    rows = sqlite.get_coverage(season=season)
    return {"count": len(rows), "coverage": rows}


@router.get("/observatory/workspaces")
def list_workspaces() -> dict:
    return {"workspaces": get_sqlite().list_workspaces()}


@router.post("/observatory/workspaces")
def save_workspace(req: WorkspaceSaveRequest) -> dict:
    get_sqlite().save_workspace(req.workspace_id, req.name, req.description, req.config)
    return {"saved": True, "workspace_id": req.workspace_id}


@router.get("/predictive/hash-chain")
def verify_hash_chain() -> dict:
    return get_sqlite().verify_forecast_hash_chain()


@router.get("/predictive/codex-audit-holdout")
def get_codex_audit_holdout() -> dict:
    p = settings.apex_registry_dir / "codex_audit_holdout.json"
    if not p.exists():
        return {"status": "not_frozen_yet"}
    return json.loads(p.read_text(encoding="utf-8"))


@router.get("/v2/interfaces")
def list_v2_interfaces() -> dict:
    return {"registered_slots": v2_registry.slots()}


@router.get("/contracts")
def get_integration_contracts() -> dict:
    return INTEGRATION_CONTRACT_REGISTRY


@router.get("/research/v4-1-v5-validation")
def get_v4_1_v5_real_validation() -> dict:
    from apex.api.deps import sanitize_nonfinite_json
    from apex.validation.schemas import CRITERIA_SPEC_VERSION

    p = settings.apex_registry_dir / "v4_1_v5_real_validation.json"
    if not p.exists():
        return {
            "status": "INTEGRATED_AWAITING_REAL_DATA_RUN",
            "modules": INTEGRATION_CONTRACT_REGISTRY.get("integrated_research_modules", {}),
            "frozen_criteria_version": CRITERIA_SPEC_VERSION,
        }
    return sanitize_nonfinite_json(json.loads(p.read_text(encoding="utf-8")))
