from __future__ import annotations

"""
Versioned Integration Contracts (Priority 3) for APEX Unified Backend & Future Gemini V4.1 / V5 Modules.

Every predictive / research / strategic contract enforces explicit metadata:
  - model_version
  - as_of_timestamp
  - confidence / uncertainty_interval
  - provenance (OBSERVED | DERIVED | INTERPOLATED | STATISTICAL_ESTIMATE | PREDICTION | SIMULATION | UNAVAILABLE)
  - coverage_tier (FULLY_SUPPORTED | PARTIALLY_SUPPORTED | EXPERIMENTAL | UNAVAILABLE)
  - abstained + abstention_reason

NOTE ON RESEARCH BOUNDARY: Original V4 research outputs remain quarantined per instruction;
these contracts reserve clean drop-in slots for independently verified Gemini V4.1 & V5 modules.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

CONTRACT_SCHEMA_VERSION = "2026.12.v3-prep"

ProvenanceLiteral = Literal[
    "OBSERVED",
    "DERIVED",
    "INTERPOLATED",
    "STATISTICAL_ESTIMATE",
    "PREDICTION",
    "SIMULATION",
    "HYPOTHETICAL_SCENARIO_INPUT",
    "HISTORICAL_EMULATION",
    "UNAVAILABLE",
]

CoverageLiteral = Literal[
    "FULLY_SUPPORTED",
    "PARTIALLY_SUPPORTED",
    "EXPERIMENTAL",
    "UNAVAILABLE",
]


class PredictionEnvelope(BaseModel):
    contract_version: str = Field(default=CONTRACT_SCHEMA_VERSION)
    model_version: str
    as_of_timestamp: str
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_is_calibrated: bool = False
    uncertainty_low: Optional[float] = None
    uncertainty_high: Optional[float] = None
    uncertainty_metric: str = "quantile_80_or_95"
    provenance: ProvenanceLiteral = "PREDICTION"
    coverage: CoverageLiteral = "PARTIALLY_SUPPORTED"
    abstained: bool = False
    abstention_reason: Optional[str] = None

    @model_validator(mode="after")
    def validate_abstention_reason(self) -> "PredictionEnvelope":
        if self.abstained and not (self.abstention_reason and self.abstention_reason.strip()):
            raise ValueError("abstained=True requires a non-empty abstention_reason")
        return self


class PredictiveIntelligenceContract(BaseModel):
    envelope: PredictionEnvelope
    task: str
    subject_key: str
    season: int
    round_number: int
    lap_number: Optional[int] = None
    point_estimate: Optional[float] = None
    probability: Optional[float] = None
    horizon: str
    feature_completeness: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_abstention_consistency(self) -> "PredictiveIntelligenceContract":
        if self.envelope.abstained:
            if not (self.envelope.abstention_reason and self.envelope.abstention_reason.strip()):
                raise ValueError("abstained=True requires a non-empty envelope.abstention_reason")
            if self.point_estimate is not None or self.probability is not None:
                raise ValueError("abstained=True forbids point_estimate and probability")
        else:
            if self.point_estimate is None and self.probability is None:
                raise ValueError("abstained=False requires at least one of point_estimate or probability")
        return self


class OvertakeAutopsyContract(BaseModel):
    envelope: PredictionEnvelope
    overtake_id: str
    classification: str
    evidence_tier: Literal["CORROBORATED", "PROBABLE", "UNRESOLVED"]
    origin_corner: Optional[int] = None
    completion_corner: Optional[int] = None
    origin_detection_method: str
    stages: List[Dict[str, Any]] = Field(default_factory=list)


class CircuitIntelligenceContract(BaseModel):
    envelope: PredictionEnvelope
    circuit_id: str
    layout_version: str
    corners_count: int
    telemetry_backed_races: int
    cross_corner_edges: List[Dict[str, Any]] = Field(default_factory=list)


class StrategySimulationContract(BaseModel):
    envelope: PredictionEnvelope
    season: int
    round_number: int
    driver_code: str
    expected_total_time_s: float
    cvar90_s: float
    expected_regret_s: Optional[float] = None
    markov_sc_model: str = "PERSISTENT_MARKOV_SC_VSC"
    n_trials: int


class TyreDriverResearchContract(BaseModel):
    envelope: PredictionEnvelope
    scope: Literal["TYRE_DEGRADATION", "DRIVER_DNA", "TEAMMATE_COMPARISON"]
    entity_id: str
    sample_size: int
    effect_estimate: Optional[float] = None
    statistical_test: Optional[str] = None
    p_value_adjusted: Optional[float] = None


class CounterfactualAnalysisContract(BaseModel):
    envelope: PredictionEnvelope
    scenario_label: str
    baseline_outcome: Dict[str, Any]
    counterfactual_outcome: Dict[str, Any]
    assumptions: Dict[str, Any]
    is_observed_fact: bool = False


class ChampionshipForecastContract(BaseModel):
    envelope: PredictionEnvelope
    season: int
    through_round: int
    remaining_rounds: int
    driver_title_probs: List[Dict[str, Any]] = Field(default_factory=list)
    constructor_title_probs: List[Dict[str, Any]] = Field(default_factory=list)
    n_monte_carlo: int


class AutonomousDiscoveryContract(BaseModel):
    envelope: PredictionEnvelope
    target_module_generation: Literal["GEMINI_V4_1", "GEMINI_V5"] = "GEMINI_V4_1"
    integration_status: Literal["AWAITING_PATCH", "READY_FOR_VALIDATION", "INTEGRATED"] = "AWAITING_PATCH"
    finding_id: str
    research_question: str
    validation_status: str
    sample_size: int
    multiple_testing_method: str = "BH_FDR_AND_HOLM"
    evidence_ids: List[str] = Field(default_factory=list)


INTEGRATION_CONTRACT_REGISTRY: Dict[str, Any] = {
    "schema_version": CONTRACT_SCHEMA_VERSION,
    "domains": [
        "predictive_intelligence",
        "overtake_autopsy",
        "circuit_intelligence",
        "strategy_simulation",
        "tyre_and_driver_research",
        "counterfactual_analysis",
        "championship_forecasting",
        "autonomous_discovery",
    ],
    "reserved_future_modules": {
        "gemini_v4_1": "Mathematical correction patch for research/discovery modules (original V4 quarantined per instruction).",
        "gemini_v5": "Pending Phase V5 research/forecasting integration.",
    },
}
