from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

import json

from apex.api.deps import get_duck, get_sqlite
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
    season: Optional[int] = Field(default=None, ge=1950, le=2100)
    circuit_id: Optional[str] = None
    driver: Optional[str] = None
    constructor_id: Optional[str] = None
    compound: Optional[str] = None
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0, allow_inf_nan=False)
    limit: int = Field(default=100, ge=1, le=500)


class CopilotContext(BaseModel):
    model_config = ConfigDict(extra="ignore")

    season: Optional[int] = Field(default=None, ge=1950, le=2100)
    round_number: Optional[int] = Field(default=None, ge=1, le=30)
    driver_code: Optional[str] = Field(default=None, pattern=r"^[A-Za-z]{2,4}$")
    constructor_id: Optional[str] = Field(default=None, max_length=64)
    circuit_id: Optional[str] = Field(default=None, max_length=64)


class CopilotRequest(BaseModel):
    question: str = Field(min_length=3, max_length=600)
    context: CopilotContext = Field(default_factory=CopilotContext)


class WorkspaceSaveRequest(BaseModel):
    workspace_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    config: Dict[str, Any] = Field(default_factory=dict)


@router.get("/predictive/models")
def list_models(target: Optional[str] = None) -> dict:
    sqlite = get_sqlite()
    models = sqlite.list_models(target=target)
    return {"count": len(models), "models": models}


@router.get("/predictive/backtest")
def run_backtest(
    season: int = Query(..., ge=1950, le=2100),
    round_number: int = Query(..., ge=1, le=30),
    lap_number: int = Query(15, ge=3, le=85),
    freeze_record: bool = False,
) -> dict:
    bt = HistoricalBacktester(get_sqlite(), get_duck())
    return bt.run_lap_backtest(season, round_number, lap_number, freeze_record=freeze_record)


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
    return cp.ask(req.question, req.context.model_dump(exclude_none=True))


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
def get_data_coverage(season: Optional[int] = Query(None, ge=1950, le=2100)) -> dict:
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
