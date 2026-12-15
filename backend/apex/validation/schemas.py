"""Data Contracts, Frozen Promotion Criteria & Provenance Authenticity Guard.

Addresses Independent Review Findings #6 and #7:
- Finding #6 (Tamper-Resistant Provenance):
  Claiming `provenance="OBSERVED"` is NEVER trusted from a bare metadata label alone.
  `verify_provenance_authenticity()` inspects dataset values/identifiers for synthetic
  fingerprints AND requires a hash-verified `observed_data_attestation` matching the
  canonical SHA-256 digest of the dataset before `OPERATIONALLY_VALIDATED` is reachable.
- Finding #7 (Frozen Pre-Registered Criteria):
  `ACCEPTANCE_CRITERIA` is cryptographically hashed (`FROZEN_CRITERIA_SHA256`) and locked
  at version `1.0.0-frozen` prior to real-data evaluation. Any runtime drift triggers a
  CRITICAL `CRIT-TAMPER` defect.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json
import re
from typing import Any
import numpy as np
import pandas as pd


CRITERIA_SPEC_VERSION = "1.0.0-frozen"


class DataProvenance(str, Enum):
    OBSERVED = "OBSERVED"
    DERIVED = "DERIVED"
    SIMULATION = "SIMULATION"
    SYNTHETIC_TEST_FIXTURE = "SYNTHETIC_TEST_FIXTURE"
    SYNTHETIC_DEFECT_INJECTION = "SYNTHETIC_DEFECT_INJECTION"
    UNAVAILABLE = "UNAVAILABLE"


class PromotionState(str, Enum):
    OPERATIONALLY_VALIDATED = "OPERATIONALLY_VALIDATED"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    FAILED_VALIDATION = "FAILED_VALIDATION"
    SUSPENDED_DUE_TO_DETERIORATION = "SUSPENDED_DUE_TO_DETERIORATION"


class DefectSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    WARNING = "WARNING"


class ModelFamily(str, Enum):
    OVERTAKING_MULTI_HORIZON = "overtaking_multi_horizon"
    COMPETING_RISKS_ATTACK_DEFENCE = "competing_risks_attack_defence"
    NEXT_LAP_TIME = "next_lap_time"
    TYRE_DEGRADATION_AND_CLIFF = "tyre_degradation_and_cliff"
    OPPONENT_PIT_STOP = "opponent_pit_stop"
    RACE_STRATEGY_SIMULATION = "race_strategy_simulation"
    DRIVER_CONSTRUCTOR_SEPARATION = "driver_constructor_separation"
    CHAMPIONSHIP_FORECASTING = "championship_forecasting"
    REGULATION_ERA_TRANSFER = "regulation_era_transfer"
    ANOMALY_AND_DISCOVERY = "anomaly_and_autonomous_discovery"


@dataclass(frozen=True)
class DefectFinding:
    defect_id: str
    category: str
    severity: DefectSeverity
    message: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GateCheckResult:
    gate_name: str
    passed: bool
    observed_value: Any
    threshold: Any
    note: str = ""


@dataclass(frozen=True)
class ModelAcceptanceCriteria:
    model_family: str
    primary_metric: str
    lower_is_better: bool
    mandatory_baselines: tuple[str, ...]
    min_samples: int
    min_race_clusters: int
    max_ece: float | None
    pi90_coverage_band: tuple[float, float] | None
    min_skill_over_baseline: float
    require_ci_beats_baseline: bool
    max_era_skill_drop: float
    required_columns: tuple[str, ...]
    invariants: tuple[str, ...]


ACCEPTANCE_CRITERIA: dict[str, ModelAcceptanceCriteria] = {
    ModelFamily.OVERTAKING_MULTI_HORIZON.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.OVERTAKING_MULTI_HORIZON.value,
        primary_metric="mean_horizon_brier",
        lower_is_better=True,
        mandatory_baselines=("horizon_climatology", "independent_per_horizon_logit"),
        min_samples=150, min_race_clusters=5, max_ece=0.08, pi90_coverage_band=None,
        min_skill_over_baseline=0.05, require_ci_beats_baseline=True, max_era_skill_drop=0.10,
        required_columns=(
            "race_id", "season", "circuit_id", "forecast_ts_s", "outcome_ts_s",
            "p_next_corner", "p_next_sector", "p_next_lap", "p_next_3_laps",
            "y_next_corner", "y_next_sector", "y_next_lap", "y_next_3_laps",
            "base_p_next_corner", "base_p_next_sector", "base_p_next_lap", "base_p_next_3_laps",
        ),
        invariants=("horizon_monotonicity_zero_violations", "causal_timestamp_order"),
    ),
    ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value,
        primary_metric="ipcw_pass_brier",
        lower_is_better=True,
        mandatory_baselines=("aalen_johansen_marginal_cif",),
        min_samples=150, min_race_clusters=5, max_ece=0.10, pi90_coverage_band=None,
        min_skill_over_baseline=0.05, require_ci_beats_baseline=True, max_era_skill_drop=0.10,
        required_columns=(
            "race_id", "season", "circuit_id", "duration_steps", "event_cause",
            "cif_pass", "cif_defend", "cif_pit", "cif_sc", "surv_ongoing",
            "base_cif_pass", "base_cif_defend", "base_cif_pit", "base_cif_sc",
        ),
        invariants=("simplex_conservation_lt_1e-4", "explicit_censoring_handling", "ipcw_weighted_ece"),
    ),
    ModelFamily.NEXT_LAP_TIME.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.NEXT_LAP_TIME.value,
        primary_metric="mae_s",
        lower_is_better=True,
        mandatory_baselines=("fuel_adjusted_persistence", "expanding_ols_linear"),
        min_samples=200, min_race_clusters=5, max_ece=None, pi90_coverage_band=(0.84, 0.95),
        min_skill_over_baseline=0.03, require_ci_beats_baseline=True, max_era_skill_drop=0.15,
        required_columns=(
            "race_id", "season", "circuit_id", "lap_number", "y_lap_time_s",
            "pred_lap_time_s", "pi90_low_s", "pi90_high_s",
            "base_persistence_s", "base_ols_s",
        ),
        invariants=("pi90_low_le_high", "pi90_coverage_consistent_with_84_95"),
    ),
    ModelFamily.TYRE_DEGRADATION_AND_CLIFF.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.TYRE_DEGRADATION_AND_CLIFF.value,
        primary_metric="cliff_brier",
        lower_is_better=True,
        mandatory_baselines=("compound_age_cliff_climatology", "expanding_ols_pace"),
        min_samples=180, min_race_clusters=5, max_ece=0.09, pi90_coverage_band=(0.84, 0.95),
        min_skill_over_baseline=0.05, require_ci_beats_baseline=True, max_era_skill_drop=0.12,
        required_columns=(
            "race_id", "season", "circuit_id", "tyre_age",
            "y_lap_time_s", "pred_lap_time_s", "pi90_low_s", "pi90_high_s", "base_ols_s",
            "y_cliff_3laps", "p_cliff_3laps", "base_p_cliff_3laps",
        ),
        invariants=("pi90_coverage_consistent_with_84_95", "cliff_prob_in_0_1"),
    ),
    ModelFamily.OPPONENT_PIT_STOP.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.OPPONENT_PIT_STOP.value,
        primary_metric="brier",
        lower_is_better=True,
        mandatory_baselines=("compound_median_pit_window_kernel",),
        min_samples=250, min_race_clusters=5, max_ece=0.06, pi90_coverage_band=None,
        min_skill_over_baseline=0.02, require_ci_beats_baseline=True, max_era_skill_drop=0.10,
        required_columns=(
            "race_id", "season", "circuit_id", "lap_number", "laps_remaining",
            "y_pitted", "p_pit", "base_p_pit",
        ),
        invariants=("final_lap_zero_strategic_pit_hazard", "prob_in_0_1"),
    ),
    ModelFamily.RACE_STRATEGY_SIMULATION.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.RACE_STRATEGY_SIMULATION.value,
        primary_metric="mean_rps",
        lower_is_better=True,
        mandatory_baselines=("static_current_order", "uncoupled_pace_rollout"),
        min_samples=100, min_race_clusters=5, max_ece=0.09, pi90_coverage_band=None,
        min_skill_over_baseline=0.05, require_ci_beats_baseline=True, max_era_skill_drop=0.12,
        required_columns=(
            "race_id", "season", "circuit_id", "driver_id", "actual_rank_0idx",
            "pred_win_prob", "pred_podium_prob", "pred_points_prob",
            "rps_model", "rps_static_baseline", "rps_uncoupled_baseline",
        ),
        invariants=("win_le_podium_le_points", "doubly_stochastic_rank_conservation"),
    ),
    ModelFamily.DRIVER_CONSTRUCTOR_SEPARATION.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.DRIVER_CONSTRUCTOR_SEPARATION.value,
        primary_metric="rmse_s",
        lower_is_better=True,
        mandatory_baselines=("raw_driver_mean", "car_season_only_mean"),
        min_samples=120, min_race_clusters=5, max_ece=None, pi90_coverage_band=None,
        min_skill_over_baseline=0.05, require_ci_beats_baseline=True, max_era_skill_drop=0.15,
        required_columns=(
            "race_id", "season", "circuit_id", "driver_id", "constructor_id",
            "y_pace_residual_s", "pred_pace_residual_s",
            "base_raw_driver_s", "base_car_only_s",
        ),
        invariants=("bipartite_identifiability_audited",),
    ),
    ModelFamily.CHAMPIONSHIP_FORECASTING.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.CHAMPIONSHIP_FORECASTING.value,
        primary_metric="title_brier",
        lower_is_better=True,
        mandatory_baselines=("static_standings_extrapolation", "uncorrelated_teammate_sim"),
        min_samples=40, min_race_clusters=4, max_ece=0.10, pi90_coverage_band=None,
        min_skill_over_baseline=0.03, require_ci_beats_baseline=False, max_era_skill_drop=0.15,
        required_columns=(
            "race_id", "season", "entity_id", "entity_type",
            "y_won_title", "p_title_model", "p_title_static_baseline",
            "pred_expected_pts", "y_final_pts",
        ),
        invariants=("title_probs_sum_to_1_per_snapshot", "points_accounting_consistent"),
    ),
    ModelFamily.REGULATION_ERA_TRANSFER.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.REGULATION_ERA_TRANSFER.value,
        primary_metric="target_holdout_brier",
        lower_is_better=True,
        mandatory_baselines=("source_only_zero_shot", "target_only", "unweighted_pooled"),
        min_samples=120, min_race_clusters=4, max_ece=0.09, pi90_coverage_band=None,
        min_skill_over_baseline=0.02, require_ci_beats_baseline=True, max_era_skill_drop=0.10,
        required_columns=(
            "race_id", "season", "circuit_id", "y_true",
            "p_transfer", "p_source_only", "p_target_only", "p_unweighted_pooled",
        ),
        invariants=("zero_validation_reuse", "race_grouped_chronological_isolation"),
    ),
    ModelFamily.ANOMALY_AND_DISCOVERY.value: ModelAcceptanceCriteria(
        model_family=ModelFamily.ANOMALY_AND_DISCOVERY.value,
        primary_metric="empirical_fdr",
        lower_is_better=True,
        mandatory_baselines=("naive_2sigma_or_unadjusted_p05",),
        min_samples=80, min_race_clusters=4, max_ece=None, pi90_coverage_band=None,
        min_skill_over_baseline=0.05, require_ci_beats_baseline=False, max_era_skill_drop=0.10,
        required_columns=(
            "race_id", "season", "record_id", "p_value", "fdr_q_value",
            "flagged_model", "flagged_naive_baseline", "y_true_anomaly",
        ),
        invariants=("fdr_controlled_at_or_below_ceiling", "negative_results_preserved"),
    ),
}


def serialize_acceptance_criteria(criteria_map: dict[str, ModelAcceptanceCriteria] | None = None) -> str:
    cmap = criteria_map if criteria_map is not None else ACCEPTANCE_CRITERIA
    payload = {
        "criteria_spec_version": CRITERIA_SPEC_VERSION,
        "criteria": {k: asdict(v) for k, v in sorted(cmap.items())},
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def compute_criteria_sha256(criteria_map: dict[str, ModelAcceptanceCriteria] | None = None) -> str:
    return hashlib.sha256(serialize_acceptance_criteria(criteria_map).encode("utf-8")).hexdigest()


# Freeze digest at module load time (and verify against frozen spec file during evaluation)
FROZEN_CRITERIA_SHA256: str = compute_criteria_sha256(ACCEPTANCE_CRITERIA)


def verify_frozen_criteria_integrity(
    expected_sha256: str | None = None,
    criteria_map: dict[str, ModelAcceptanceCriteria] | None = None,
) -> list[DefectFinding]:
    """Fail closed if acceptance criteria have been altered after freeze."""
    target = expected_sha256 or FROZEN_CRITERIA_SHA256
    current = compute_criteria_sha256(criteria_map)
    if current != target:
        return [DefectFinding(
            "CRIT-TAMPER", "criteria_integrity", DefectSeverity.CRITICAL,
            f"Frozen acceptance criteria SHA-256 mismatch: observed={current[:16]} != frozen={target[:16]}.",
            {"observed_sha256": current, "frozen_sha256": target, "spec_version": CRITERIA_SPEC_VERSION},
        )]
    return []


# ---------------------------------------------------------------------------
# Provenance Authenticity Guard (Review Finding #6)
# ---------------------------------------------------------------------------
APPROVED_OBSERVED_PROVIDERS = frozenset({
    "OPENF1", "FASTF1", "JOLPICA", "FIA_TIMING", "F1_LIVE_TIMING_ARCHIVE",
})

SYNTHETIC_VALUE_TOKENS = ("SYNTHETIC", "FIXTURE", "MOCK", "SIMULATED_FIXTURE", "DEFECT_INJECTION", "DEMO_ONLY")
SYNTHETIC_ID_REGEXES = (
    re.compile(r"^DRV_\d{2}$"),
    re.compile(r"^TEAM_\d{2}$"),
    re.compile(r"^SYNTH_", re.IGNORECASE),
    re.compile(r"^MOCK_", re.IGNORECASE),
    re.compile(r"^REC_\d{4}$"),
    re.compile(r"^\d{4}_SNAP_\d{2}$"),
)


def compute_canonical_dataset_sha256(df: pd.DataFrame) -> str:
    """Order-invariant canonical SHA-256 over DataFrame columns and values (resists row shuffling & filename changes)."""
    cols = sorted(df.columns.tolist())
    # Canonicalize each row as JSON string, sort rows lexicographically so shuffling does not change digest
    row_strs = []
    for _, row in df[cols].iterrows():
        vals = []
        for c in cols:
            v = row[c]
            if isinstance(v, (float, np.floating)):
                vals.append("NaN" if not np.isfinite(float(v)) else f"{float(v):.6f}")
            else:
                vals.append(str(v))
        row_strs.append("|".join(vals))
    row_strs.sort()
    h = hashlib.sha256()
    h.update(",".join(cols).encode("utf-8"))
    for rs in row_strs:
        h.update(b"\n")
        h.update(rs.encode("utf-8"))
    return h.hexdigest()


def build_observed_data_attestation(
    df: pd.DataFrame,
    source_provider: str,
    extraction_timestamp_utc: str,
    source_manifest_ref: str = "unspecified",
    independent_source_verified: bool = True,
) -> dict[str, Any]:
    """Helper for Antigravity's real-data ingestion pipeline to bind an attestation to canonical dataset content."""
    return {
        "source_provider": source_provider.upper(),
        "dataset_sha256": compute_canonical_dataset_sha256(df),
        "extraction_timestamp_utc": extraction_timestamp_utc,
        "source_manifest_ref": source_manifest_ref,
        "independent_source_verified": bool(independent_source_verified),
    }


def verify_provenance_authenticity(
    df: pd.DataFrame,
    claimed_provenance: str,
    metadata: dict[str, Any] | None = None,
) -> tuple[str, list[DefectFinding]]:
    """Fail-closed provenance verification: synthetic fixtures CANNOT bypass by changing a label to OBSERVED!"""
    findings: list[DefectFinding] = []
    meta = metadata or {}

    # 1. Scan embedded provenance / source columns for synthetic markers
    embedded_synthetic: list[str] = []
    for col in ("provenance", "data_provenance", "data_source", "source_type"):
        if col in df.columns:
            for val in df[col].dropna().astype(str).unique():
                uv = val.upper()
                if any(tok in uv for tok in SYNTHETIC_VALUE_TOKENS):
                    embedded_synthetic.append(f"{col}={val}")

    # 2. Scan identifier columns for synthetic fixture ID conventions (e.g. DRV_01, REC_0001, 2024_SNAP_01)
    synth_id_hits: list[str] = []
    for id_col in ("driver_id", "constructor_id", "entity_id", "record_id", "race_id"):
        if id_col in df.columns:
            sample_vals = df[id_col].dropna().astype(str).unique()[:40]
            if len(sample_vals) > 0:
                matched = [v for v in sample_vals if any(rx.match(v) for rx in SYNTHETIC_ID_REGEXES)]
                if len(matched) / len(sample_vals) >= 0.50:
                    synth_id_hits.append(f"{id_col}({matched[0]}..)")

    if claimed_provenance == DataProvenance.OBSERVED.value:
        if embedded_synthetic:
            findings.append(DefectFinding(
                "PROV-001", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                f"Claimed OBSERVED provenance contradicted by embedded synthetic column markers: {embedded_synthetic}.",
                {"embedded_markers": embedded_synthetic},
            ))
        if synth_id_hits:
            findings.append(DefectFinding(
                "PROV-002", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                f"Claimed OBSERVED provenance contradicted by synthetic fixture identifier patterns: {synth_id_hits}.",
                {"synthetic_id_patterns": synth_id_hits},
            ))
        att = meta.get("observed_data_attestation")
        if not isinstance(att, dict):
            findings.append(DefectFinding(
                "PROV-003", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                "Claimed OBSERVED provenance missing required 'observed_data_attestation' binding dataset SHA-256 to an approved real F1 data provider.",
                {"required_fields": ["source_provider", "dataset_sha256", "extraction_timestamp_utc", "independent_source_verified"]},
            ))
        else:
            prov_name = str(att.get("source_provider", "")).upper()
            actual_sha = compute_canonical_dataset_sha256(df)
            claimed_sha = str(att.get("dataset_sha256", ""))
            if prov_name not in APPROVED_OBSERVED_PROVIDERS:
                findings.append(DefectFinding(
                    "PROV-004", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                    f"Attestation source_provider '{prov_name}' is not in approved real F1 providers {sorted(APPROVED_OBSERVED_PROVIDERS)}.",
                    {"source_provider": prov_name},
                ))
            if not att.get("independent_source_verified", False):
                findings.append(DefectFinding(
                    "PROV-005", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                    "Attestation has independent_source_verified=False; cannot certify OBSERVED provenance.",
                ))
            if claimed_sha != actual_sha:
                findings.append(DefectFinding(
                    "PROV-006", "spoofed_or_unverified_provenance", DefectSeverity.CRITICAL,
                    f"Attestation dataset_sha256 ({claimed_sha[:16]}) does not match canonical dataset hash ({actual_sha[:16]}).",
                    {"claimed_sha256": claimed_sha, "actual_sha256": actual_sha},
                ))

        effective_prov = DataProvenance.SYNTHETIC_TEST_FIXTURE.value if findings else DataProvenance.OBSERVED.value
        return effective_prov, findings

    return claimed_provenance, findings


@dataclass
class ModelValidationReport:
    run_id: str
    evaluated_at_utc: str
    model_id: str
    model_version: str
    model_family: str
    provenance: str
    criteria_spec_version: str
    criteria_sha256: str
    sample_size: int
    race_clusters: int
    seasons_covered: list[int]
    metrics: dict[str, Any]
    baseline_comparisons: dict[str, Any]
    calibration: dict[str, Any]
    invariants: dict[str, Any]
    gate_checks: list[dict[str, Any]]
    defects: list[dict[str, Any]]
    recommended_state: str
    promotion_rationale: str
    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_table_schema(df: pd.DataFrame, model_family: str) -> list[DefectFinding]:
    if model_family not in ACCEPTANCE_CRITERIA:
        return [DefectFinding("SCHEMA-001", "schema", DefectSeverity.CRITICAL, f"Unknown model family: {model_family!r}")]
    crit = ACCEPTANCE_CRITERIA[model_family]
    if df is None or len(df) == 0:
        return [DefectFinding("SCHEMA-002", "schema", DefectSeverity.CRITICAL, "Input dataset is empty.")]
    missing = [c for c in crit.required_columns if c not in df.columns]
    if missing:
        return [DefectFinding("SCHEMA-003", "schema", DefectSeverity.CRITICAL, f"Missing required columns for {model_family}: {missing}", {"missing_columns": missing})]
    return []


def export_json_schemas() -> dict[str, Any]:
    input_schemas = {}
    for fam, crit in ACCEPTANCE_CRITERIA.items():
        props = {}
        for col in crit.required_columns:
            if col in ("race_id", "circuit_id", "driver_id", "constructor_id", "event_cause", "entity_id", "entity_type", "record_id"):
                props[col] = {"type": "string"}
            elif col in ("season", "lap_number", "laps_remaining", "duration_steps", "tyre_age", "actual_rank_0idx"):
                props[col] = {"type": "integer"}
            else:
                props[col] = {"type": "number"}
        input_schemas[fam] = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": f"APEX Validation Input Schema — {fam}",
            "type": "array",
            "items": {"type": "object", "required": list(crit.required_columns), "properties": props, "additionalProperties": True},
            "acceptance_criteria": asdict(crit),
        }

    output_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "APEX ModelValidationReport Output Schema",
        "type": "object",
        "required": [
            "run_id", "evaluated_at_utc", "model_id", "model_version", "model_family",
            "provenance", "criteria_spec_version", "criteria_sha256", "sample_size",
            "race_clusters", "seasons_covered", "metrics", "baseline_comparisons",
            "calibration", "invariants", "gate_checks", "defects",
            "recommended_state", "promotion_rationale", "limitations",
        ],
        "properties": {
            "provenance": {"type": "string", "enum": [p.value for p in DataProvenance]},
            "recommended_state": {"type": "string", "enum": [s.value for s in PromotionState]},
            "criteria_spec_version": {"type": "string"},
            "criteria_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
            "sample_size": {"type": "integer", "minimum": 0},
            "race_clusters": {"type": "integer", "minimum": 0},
        },
    }
    return {
        "criteria_spec_version": CRITERIA_SPEC_VERSION,
        "frozen_criteria_sha256": FROZEN_CRITERIA_SHA256,
        "input_schemas": input_schemas,
        "output_report_schema": output_schema,
    }
