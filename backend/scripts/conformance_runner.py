from __future__ import annotations

"""
Standalone Mathematical Conformance & Real-Data Audit Runner (Fixes V3 Defect #12).

- Runs exact closed-form mathematical reference invariants (zero external data required).
- When auditing real historical encounter CSVs (`--encounters-csv`): FAILS CLOSED (`sys.exit(1)`)
  if schema is incomplete, insufficient race clusters exist (<5), any of the 14 leakage checks
  fails or returns NOT_VERIFIABLE!
"""

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.models.leakage_audit_v3 import DataLeakageViolation, HoldoutAuditDB, audit_no_leakage
from apex.processing.reliability import ReliabilityIntelligenceEngine, smooth_expected_points
from apex.v2_interfaces import (
    CausalOnlineHMMMapMatcher,
    CompetingRiskEncounterModel,
    DynamicBayesianOvertakeUpdater,
    HierarchicalDriverCircuitModel,
    RegulationTransferAdapter,
    evaluate_shadow_promotion_gate,
)


def exact_cvar_upper(samples: np.ndarray, alpha: float = 0.80) -> tuple[float, float]:
    arr = np.sort(np.asarray(samples, dtype=float))
    k = max(1, int(math.ceil((1.0 - alpha) * len(arr))))
    tail = arr[len(arr) - k :]
    mcse = float(np.std(tail, ddof=1) / math.sqrt(len(tail))) if len(tail) > 1 else 0.0
    return float(np.mean(tail)), mcse


def run_closed_form_reference_checks() -> Dict[str, bool]:
    checks: Dict[str, bool] = {}

    # 1. Exact DerSimonian-Laird tau^2_DL = 50/48, mu_FE = 25/9
    dl = HierarchicalDriverCircuitModel().fit_partial_pooling({"A": [2.0] * 4, "B": [5.0], "C": [3.0] * 4}, known_within_var=1.0)
    checks["dersimonian_laird_tau_sq_exact"] = abs(dl["tau_sq_dl"] - (50.0 / 48.0)) < 1e-5
    checks["dersimonian_laird_fe_mean_exact"] = abs(dl["grand_mean_fe"] - (25.0 / 9.0)) < 1e-5

    # 2. Exact CVaR80([1..10]) = 9.5
    checks["cvar_upper_80_exact"] = abs(exact_cvar_upper(np.arange(1.0, 11.0), 0.80)[0] - 9.5) < 1e-6

    # 3. Smooth points interpolation P(2.5) = 16.5
    checks["smooth_points_exact"] = abs(smooth_expected_points(2.5) - 16.5) < 1e-6

    # 4. FIA 2026 vs 2027 MGU-K pool limit (3 in 2026, 2 in 2027)
    rel = ReliabilityIntelligenceEngine()
    checks["fia_2026_mguk_limit_3"] = rel.compute_grid_penalty(2026, "MGU_K", 2)["own_penalty_places"] == 0
    checks["fia_2027_mguk_limit_2"] = rel.compute_grid_penalty(2027, "MGU_K", 2)["own_penalty_places"] == 10

    # 5. Kish ESS for [0.5, 0.5, 1.0] = 4.0 / 1.5
    _, meta = RegulationTransferAdapter().compute_sample_weights(np.array([2024, 2025, 2026]), target_season=2026, era_decay=0.5)
    checks["kish_ess_exact"] = abs(meta["kish_effective_sample_size"] - (4.0 / 1.5)) < 0.02

    # 6. Hand-verified IPCW weight & horizon overflow check (Defect #13 & #14)
    crm = CompetingRiskEncounterModel(max_steps=3)
    crm._censoring_surv_g = {0: 1.0, 1: 0.8, 2: 0.8, 3: 0.5}
    test_ipcw_df = pd.DataFrame(
        [
            {"duration_steps": 5, "event_cause": "PASS_CONVERTED"},  # beyond horizon T=3 -> y=0, w=1/G(3)=2.0
            {"duration_steps": 2, "event_cause": "PASS_CONVERTED"},  # occurred at t=2 <= 3 -> y=1, w=1/G(1)=1.25
            {"duration_steps": 1, "event_cause": "CENSORED"},        # censored < T -> w=0
        ]
    )
    w, y = crm.compute_ipcw_weights_and_targets(test_ipcw_df, "PASS_CONVERTED")
    checks["competing_risk_horizon_overflow_y0"] = bool(y[0] == 0.0 and abs(w[0] - 2.0) < 1e-6)
    checks["competing_risk_ipcw_exact_weights"] = bool(y[1] == 1.0 and abs(w[1] - 1.25) < 1e-6 and w[2] == 0.0)
    return checks


def audit_real_encounters_csv(csv_path: str) -> Dict[str, Any]:
    df = pd.read_csv(csv_path)
    required = {
        "session_id", "race_chronological_order", "forecast_ts_s", "outcome_ts_s",
        "outcome_converted", "scheduled_total_laps", "actual_completed_laps",
        "lap_number", "provenance", "feature_computed_at_ts",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        return {"passed": False, "status": "SCHEMA_INCOMPLETE", "missing_columns": missing}

    races = (
        df[["session_id", "race_chronological_order"]]
        .drop_duplicates()
        .sort_values("race_chronological_order")["session_id"]
        .tolist()
    )
    if len(races) < 5:
        return {"passed": False, "status": "INSUFFICIENT_RACES_FOR_CLUSTER_BOOTSTRAP", "races_found": len(races), "minimum_required": 5}

    n_tr, n_va = int(len(races) * 0.6), int(len(races) * 0.2)
    tr = np.where(df["session_id"].isin(set(races[:n_tr])))[0]
    va = np.where(df["session_id"].isin(set(races[n_tr : n_tr + n_va])))[0]
    te = np.where(df["session_id"].isin(set(races[n_tr + n_va :])))[0]
    feats = [
        c for c in [
            "gap_s", "closing_rate_mps", "tyre_age_delta", "relative_pace_delta_s",
            "overtaking_aid_eligible", "corner_exit_speed_delta_kph", "lap_progress_ratio",
        ]
        if c in df.columns
    ]
    if not feats:
        return {"passed": False, "status": "INSUFFICIENT_MANDATORY_EVIDENCE", "reason": "No required feature columns present."}

    with tempfile.TemporaryDirectory() as tmpd:
        guard_db = HoldoutAuditDB(Path(tmpd) / "audit_guard.sqlite")
        try:
            rep = audit_no_leakage(
                df,
                feats,
                "forecast_ts_s",
                "outcome_ts_s",
                "session_id",
                tr,
                va,
                te,
                target_col="outcome_converted",
                cal_idx=va,
                expected_provenance="OBSERVED",
                eligibility_filter_tags=["causal_on_track_green"],
                feature_timestamp_cols=["feature_computed_at_ts"],
                holdout_guard_db=guard_db,
                task_name="conformance_real_data_audit",
                model_version_id="conformance-runner",
                strict_require_all_14=True,
                raise_on_failure=True,
            )
            return {"passed": True, "status": "PASSED_14_CHECK_LEAKAGE_AUDIT", "holdout_races": len(races[n_tr + n_va :]), "audit": rep}
        except DataLeakageViolation as exc:
            return {"passed": False, "status": "LEAKAGE_OR_VERIFICATION_FAILED", "error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX Mathematical Conformance & Fail-Closed Real-Data Runner")
    parser.add_argument("--encounters-csv", default=None, help="Historical encounters CSV to validate")
    args = parser.parse_args()
    ref_checks = run_closed_form_reference_checks()
    all_ok = all(ref_checks.values())
    out: Dict[str, Any] = {"closed_form_reference_checks": ref_checks, "all_reference_checks_passed": all_ok}
    if args.encounters_csv:
        real_res = audit_real_encounters_csv(args.encounters_csv)
        out["real_data_audit"] = real_res
        if not real_res.get("passed"):
            all_ok = False
    out["passed"] = all_ok
    print(json.dumps(out, indent=2))
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
