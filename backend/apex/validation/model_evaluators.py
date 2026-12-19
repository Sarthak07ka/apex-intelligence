"""Executable Scientific Validation Modules for ALL 10 APEX Model Families.

Every evaluator:
1. Verifies frozen pre-registered acceptance criteria integrity (`verify_frozen_criteria_integrity`).
2. Verifies tamper-resistant provenance authenticity (`verify_provenance_authenticity`).
3. Computes proper scoring rules, paired race-clustered baseline comparisons, cluster-aware
   interval coverage CIs, and mathematical invariants.
4. Executes the 12-category AdversarialScientificAuditor and fail-closed promotion logic.
"""
from __future__ import annotations
from dataclasses import asdict
from datetime import datetime, timezone
import sqlite3
import uuid
from typing import Any
import networkx as nx
import numpy as np
import pandas as pd

from apex.db.workstation_archive import permitted_race
from apex.validation.adversarial_suite import AdversarialScientificAuditor
from apex.validation.historical_splits import HoldoutIsolationLedger, compute_holdout_signature
from apex.validation.metrics_and_stats import (
    brier_score, brier_skill_score, cox_calibration_slope_intercept,
    log_loss_binary, mae, paired_race_clustered_comparison,
    race_clustered_bootstrap_ci, rmse, weighted_expected_calibration_error,
)
from apex.validation.promotion_registry import decide_promotion_state
from apex.validation.schemas import (
    ACCEPTANCE_CRITERIA, CRITERIA_SPEC_VERSION, FROZEN_CRITERIA_SHA256,
    DataProvenance, DefectFinding, DefectSeverity, GateCheckResult,
    ModelFamily, ModelValidationReport, PromotionState, compute_criteria_sha256,
    validate_table_schema, verify_frozen_criteria_integrity,
    verify_provenance_authenticity,
)


def _finalize_report(
    model_id: str, model_version: str, model_family: str, df: pd.DataFrame,
    claimed_provenance: str, metrics: dict[str, Any], baseline_comparisons: dict[str, Any],
    calibration: dict[str, Any], invariants: dict[str, Any],
    gate_checks: list[GateCheckResult], defects: list[DefectFinding],
    limitations: list[str], metadata: dict[str, Any] | None = None,
) -> ModelValidationReport:
    meta = metadata or {}
    crit = ACCEPTANCE_CRITERIA[model_family]
    all_defects = list(defects)

    # 1. Frozen acceptance criteria integrity check (Finding #7)
    all_defects.extend(verify_frozen_criteria_integrity(expected_sha256=meta.get("expected_criteria_sha256", FROZEN_CRITERIA_SHA256)))

    # 2. Tamper-resistant provenance authenticity check (Finding #6)
    effective_prov, prov_defects = verify_provenance_authenticity(df, claimed_provenance, metadata=meta)
    all_defects.extend(prov_defects)

    n = int(len(df))
    r_clusters = int(df["race_id"].nunique()) if "race_id" in df.columns else 0
    seasons = sorted(int(s) for s in df["season"].dropna().unique()) if "season" in df.columns else []

    state, rationale = decide_promotion_state(
        provenance=effective_prov, gate_checks=gate_checks, defects=all_defects,
        sample_size=n, race_clusters=r_clusters,
        min_samples=crit.min_samples, min_race_clusters=crit.min_race_clusters,
        previously_operationally_validated=bool(meta.get("previously_operationally_validated", False)),
    )
    if state == PromotionState.OPERATIONALLY_VALIDATED and any(d.defect_id == "ADV-02E" for d in all_defects):
        state = PromotionState.FAILED_VALIDATION
        rationale = "Operational validation blocked: persistent holdout exposure tracking was not supplied."
    lims = list(limitations)
    if effective_prov != DataProvenance.OBSERVED.value:
        lims.append(f"Evaluated on provenance='{effective_prov}' (non-observed); does NOT establish real-world Formula 1 predictive accuracy.")

    return ModelValidationReport(
        run_id=f"VAL-{uuid.uuid4().hex[:12].upper()}",
        evaluated_at_utc=datetime.now(timezone.utc).isoformat(),
        model_id=model_id, model_version=model_version, model_family=model_family,
        provenance=effective_prov, criteria_spec_version=CRITERIA_SPEC_VERSION,
        criteria_sha256=compute_criteria_sha256(),
        sample_size=n, race_clusters=r_clusters, seasons_covered=seasons,
        metrics=metrics, baseline_comparisons=baseline_comparisons,
        calibration=calibration, invariants=invariants,
        gate_checks=[asdict(g) for g in gate_checks],
        defects=[{**asdict(d), "severity": d.severity.value} for d in all_defects],
        recommended_state=state.value, promotion_rationale=rationale, limitations=lims,
    )


def _common_adversarial_checks(
    aud: AdversarialScientificAuditor, df: pd.DataFrame, model_family: str,
    model_id: str, model_version: str, numeric_cols: list[str],
    feature_cols: list[str] | None, target_col: str | None,
    metadata: dict[str, Any], holdout_ledger: HoldoutIsolationLedger | None,
) -> list[DefectFinding]:
    defects: list[DefectFinding] = []
    if metadata.get("_require_persistent_holdout") and holdout_ledger is None:
        defects.append(DefectFinding(
            "ADV-02E", "holdout_tracking", DefectSeverity.WARNING,
            "Observed-data operational validation requires a persistent holdout ledger.",
        ))
    defects.extend(aud.check_missing_telemetry_and_unreliability(df, numeric_cols))
    defects.extend(aud.check_future_information_leakage(df, feature_cols=feature_cols, target_col=target_col))
    defects.extend(aud.check_survivorship_bias(df, filter_tags=metadata.get("filter_tags")))
    defects.extend(aud.check_future_conditioned_selection(df, filter_tags=metadata.get("filter_tags"), target_col=target_col, selection_indicator_col=metadata.get("selection_indicator_col")))
    sig = compute_holdout_signature(df, np.arange(len(df))) if "race_id" in df.columns and len(df) else None
    defects.extend(aud.check_holdout_contamination_and_reuse(
        train_races=set(metadata.get("train_races", [])),
        cal_races=set(metadata.get("cal_races", [])),
        test_races=set(df["race_id"].astype(str).unique()) if "race_id" in df.columns else None,
        holdout_signature=sig, holdout_ledger=holdout_ledger,
        model_family=model_family, model_id=model_id, model_version=model_version,
        max_holdout_touches=int(metadata.get("max_holdout_touches", 3)),
    ))
    return defects


def evaluate_overtaking_multi_horizon(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.OVERTAKING_MULTI_HORIZON.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    horizons = ("next_corner", "next_sector", "next_lap", "next_3_laps")
    p_cols, y_cols, b_cols = [f"p_{h}" for h in horizons], [f"y_{h}" for h in horizons], [f"base_p_{h}" for h in horizons]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, p_cols + y_cols + b_cols, meta.get("feature_cols"), "y_next_3_laps", meta, holdout_ledger))

    mono_viol = int(np.sum(np.any(np.diff(df[p_cols].values.astype(float), axis=1) < -1e-9, axis=1)))
    if mono_viol > 0:
        defects.append(DefectFinding("INV-M1-MONO", "invariant_violation", DefectSeverity.CRITICAL, f"Horizon monotonicity violated on {mono_viol} rows.", {"violations": mono_viol}))

    per_h, m_all, b_all, eces = {}, [], [], []
    races = df["race_id"].astype(str).values
    for h in horizons:
        yt, yp, yb = df[f"y_{h}"].values.astype(float), df[f"p_{h}"].values.astype(float), df[f"base_p_{h}"].values.astype(float)
        ml, bl = (yp - yt) ** 2, (yb - yt) ** 2
        m_all.append(ml); b_all.append(bl)
        eh = weighted_expected_calibration_error(yt, yp); eces.append(eh)
        cmp_h = paired_race_clustered_comparison(races, ml, bl, lower_is_better=True)
        per_h[h] = {"brier": round(float(np.mean(ml)), 4), "baseline_brier": round(float(np.mean(bl)), 4), "bss": round(brier_skill_score(float(np.mean(ml)), float(np.mean(bl))), 4), "log_loss": round(log_loss_binary(yt, yp), 4), "ece": eh, "paired_vs_baseline": cmp_h}
        defects.extend(aud.check_probability_calibration(yt, yp, max_ece=crit.max_ece or 0.08))

    mean_ml, mean_bl = np.mean(np.vstack(m_all), axis=0), np.mean(np.vstack(b_all), axis=0)
    ov = paired_race_clustered_comparison(races, mean_ml, mean_bl, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("horizon_climatology", ov, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_group_overfitting(df, mean_ml, mean_bl))
    defects.extend(aud.check_regulation_era_deterioration(df, mean_ml, mean_bl, feature_cols=meta.get("feature_cols"), era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    max_ece = float(max(eces))
    gates = [
        GateCheckResult("horizon_monotonicity", mono_viol == 0, mono_viol, 0),
        GateCheckResult("max_ece_ceiling", max_ece <= (crit.max_ece or 0.08), round(max_ece, 4), crit.max_ece),
        GateCheckResult("beats_baseline_skill", ov["relative_skill"] >= crit.min_skill_over_baseline, ov["relative_skill"], crit.min_skill_over_baseline),
        GateCheckResult("race_clustered_ci_beats_baseline", bool(ov["ci95_strictly_beats_baseline"]), ov["improvement_ci95"], "> 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"mean_horizon_brier": ov["model_mean"], "per_horizon": per_h}, {"horizon_climatology": ov}, {"max_horizon_ece": round(max_ece, 5), "cox_3lap": cox_calibration_slope_intercept(df["y_next_3_laps"].values, df["p_next_3_laps"].values)}, {"horizon_monotonicity_violations": mono_viol}, gates, defects, ["Requires synchronized distance-aligned telemetry on real races."], meta)


def evaluate_competing_risks(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    cif_cols = ["cif_pass", "cif_defend", "cif_pit", "cif_sc", "surv_ongoing"]
    base_cols = ["base_cif_pass", "base_cif_defend", "base_cif_pit", "base_cif_sc"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, cif_cols + base_cols, meta.get("feature_cols"), None, meta, holdout_ledger))
    defects.extend(aud.check_censoring_integrity(df, cause_col="event_cause", used_ipcw=bool(meta.get("used_ipcw", True)), dropped_censored_rows=bool(meta.get("dropped_censored_rows", False))))

    simplex_err = float(np.max(np.abs(np.sum(df[cif_cols].values.astype(float), axis=1) - 1.0)))
    if simplex_err > 1e-4:
        defects.append(DefectFinding("INV-M2-SIMPLEX", "invariant_violation", DefectSeverity.CRITICAL, f"Simplex conservation violated (max err={simplex_err:.6f}).", {"max_simplex_err": simplex_err}))

    durs, causes = df["duration_steps"].values.astype(int), df["event_cause"].astype(str).values
    max_t = max(1, int(np.max(durs)))
    g, km_g = 1.0, {0: 1.0}
    for t in range(1, max_t + 1):
        ar = int(np.sum((durs > t) | ((durs == t) & (causes == "CENSORED"))))
        ct = int(np.sum((durs == t) & (causes == "CENSORED")))
        if ar > 0: g *= (1.0 - ct / ar)
        km_g[t] = max(0.05, g)

    per_cause, pass_cmp, pass_w_ece = {}, None, 0.0
    races = df["race_id"].astype(str).values
    for cname, pcol, bcol in (("PASS_CONVERTED", "cif_pass", "base_cif_pass"), ("DEFENDED_RETAINED", "cif_defend", "base_cif_defend"), ("PIT_STOP_ABORT", "cif_pit", "base_cif_pit"), ("SC_OR_INCIDENT_ABORT", "cif_sc", "base_cif_sc")):
        ws = np.array([0.0 if (c_i == "CENSORED" and d_i < max_t) else (1.0 / km_g.get(d_i - 1, 1.0)) for d_i, c_i in zip(durs, causes)])
        ys = np.array([1.0 if (not (c_i == "CENSORED" and d_i < max_t) and c_i == cname) else 0.0 for d_i, c_i in zip(durs, causes)])
        m = ws > 0
        yp, yb = df[pcol].values.astype(float), df[bcol].values.astype(float)
        bm, bb = brier_score(ys, yp, weights=ws), brier_score(ys, yb, weights=ws)
        wece = weighted_expected_calibration_error(ys, yp, weights=ws)
        wn = ws[m] / max(1e-9, float(np.mean(ws[m])))
        cmp_c = paired_race_clustered_comparison(races[m], wn * ((yp[m] - ys[m]) ** 2), wn * ((yb[m] - ys[m]) ** 2), lower_is_better=True)
        per_cause[cname] = {"ipcw_n": int(np.sum(m)), "ipcw_brier": round(bm, 4), "aalen_johansen_brier": round(bb, 4), "bss_vs_aj": round(brier_skill_score(bm, bb), 4), "ipcw_ece": wece, "paired_vs_aj": cmp_c}
        if cname == "PASS_CONVERTED":
            pass_cmp, pass_w_ece = cmp_c, wece
            defects.extend(aud.check_probability_calibration(ys[m], yp[m], max_ece=crit.max_ece or 0.10, weights=ws[m]))
            defects.extend(aud.check_underperforms_simple_baseline("aalen_johansen_marginal_cif", cmp_c, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
            defects.extend(aud.check_group_overfitting(df.loc[m], wn * ((yp[m] - ys[m]) ** 2), wn * ((yb[m] - ys[m]) ** 2)))
            defects.extend(aud.check_regulation_era_deterioration(df.loc[m], wn * ((yp[m] - ys[m]) ** 2), wn * ((yb[m] - ys[m]) ** 2), era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    gates = [
        GateCheckResult("simplex_conservation", simplex_err <= 1e-4, round(simplex_err, 7), "<= 1e-4"),
        GateCheckResult("pass_ipcw_ece", pass_w_ece <= (crit.max_ece or 0.10), pass_w_ece, crit.max_ece),
        GateCheckResult("pass_beats_aalen_johansen_skill", per_cause["PASS_CONVERTED"]["bss_vs_aj"] >= crit.min_skill_over_baseline, per_cause["PASS_CONVERTED"]["bss_vs_aj"], crit.min_skill_over_baseline),
        GateCheckResult("race_clustered_ci_beats_aj", bool(pass_cmp and pass_cmp["ci95_strictly_beats_baseline"]), pass_cmp["improvement_ci95"] if pass_cmp else None, "> 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"ipcw_pass_brier": per_cause["PASS_CONVERTED"]["ipcw_brier"], "censoring_rate": round(float(np.mean(causes == "CENSORED")), 4), "per_cause": per_cause}, {"aalen_johansen_pass": pass_cmp}, {"ipcw_weighted_pass_ece": pass_w_ece, "km_censoring_survival": {str(k): round(v, 4) for k, v in km_g.items()}}, {"max_simplex_error": round(simplex_err, 9)}, gates, defects, ["IPCW assumes non-informative right censoring conditional on step t."], meta)


def evaluate_next_lap_time(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.NEXT_LAP_TIME.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["y_lap_time_s", "pred_lap_time_s", "pi90_low_s", "pi90_high_s", "base_persistence_s", "base_ols_s"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), "y_lap_time_s", meta, holdout_ledger))

    y, yp = df["y_lap_time_s"].values.astype(float), df["pred_lap_time_s"].values.astype(float)
    lo, hi = df["pi90_low_s"].values.astype(float), df["pi90_high_s"].values.astype(float)
    bp, bo = df["base_persistence_s"].values.astype(float), df["base_ols_s"].values.astype(float)
    races = df["race_id"].astype(str).values

    inv_viol = int(np.sum(lo > hi + 1e-9))
    if inv_viol > 0:
        defects.append(DefectFinding("INV-M3-PI", "invariant_violation", DefectSeverity.CRITICAL, f"PI90 lower bound exceeds upper bound on {inv_viol} rows."))

    hits = ((y >= lo) & (y <= hi)).astype(float)
    band = crit.pi90_coverage_band or (0.84, 0.95)
    ci_defects, cov_info = aud.check_misleading_confidence_intervals(pi90_hits=hits, race_ids=races, pi90_band=band)
    defects.extend(ci_defects)

    abs_m, abs_p, abs_o = np.abs(y - yp), np.abs(y - bp), np.abs(y - bo)
    cmp_p = paired_race_clustered_comparison(races, abs_m, abs_p, lower_is_better=True)
    cmp_o = paired_race_clustered_comparison(races, abs_m, abs_o, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("fuel_adjusted_persistence", cmp_p, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_underperforms_simple_baseline("expanding_ols_linear", cmp_o, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_group_overfitting(df, abs_m, abs_p))
    defects.extend(aud.check_regulation_era_deterioration(df, abs_m, abs_p, era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    cov_ok = bool(cov_info is not None and not (cov_info["ci95"][1] < band[0] or cov_info["ci95"][0] > band[1]))
    gates = [
        GateCheckResult("pi90_bounds_valid", inv_viol == 0, inv_viol, 0),
        GateCheckResult("pi90_coverage_statistically_consistent_with_band", cov_ok, cov_info["ci95"] if cov_info else None, list(band)),
        GateCheckResult("beats_persistence_mae", bool(cmp_p["ci95_strictly_beats_baseline"]), cmp_p["relative_skill"], f">= {crit.min_skill_over_baseline}"),
        GateCheckResult("beats_expanding_ols_mae", bool(cmp_o["ci95_strictly_beats_baseline"]), cmp_o["relative_skill"], f">= {crit.min_skill_over_baseline}"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"mae_s": round(mae(y, yp), 4), "rmse_s": round(rmse(y, yp), 4), "mae_race_cluster_ci95": race_clustered_bootstrap_ci(races, y, yp, mae)}, {"fuel_adjusted_persistence": cmp_p, "expanding_ols_linear": cmp_o}, {"pi90_coverage_audit": cov_info, "mean_pi90_width_s": round(float(np.mean(hi - lo)), 4)}, {"pi90_inversion_violations": inv_viol}, gates, defects, ["SC/VSC and in/out-laps must be segmented or explicitly flagged."], meta)


def evaluate_tyre_degradation_and_cliff(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.TYRE_DEGRADATION_AND_CLIFF.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["y_lap_time_s", "pred_lap_time_s", "pi90_low_s", "pi90_high_s", "base_ols_s", "y_cliff_3laps", "p_cliff_3laps", "base_p_cliff_3laps"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), "y_cliff_3laps", meta, holdout_ledger))

    races = df["race_id"].astype(str).values
    y_lt, p_lt, b_ols = df["y_lap_time_s"].values.astype(float), df["pred_lap_time_s"].values.astype(float), df["base_ols_s"].values.astype(float)
    hits = ((y_lt >= df["pi90_low_s"].values.astype(float)) & (y_lt <= df["pi90_high_s"].values.astype(float))).astype(float)
    band = crit.pi90_coverage_band or (0.84, 0.95)
    ci_def, cov_info = aud.check_misleading_confidence_intervals(pi90_hits=hits, race_ids=races, pi90_band=band)
    defects.extend(ci_def)

    yc, pc, bc = df["y_cliff_3laps"].values.astype(float), df["p_cliff_3laps"].values.astype(float), df["base_p_cliff_3laps"].values.astype(float)
    defects.extend(aud.check_probability_calibration(yc, pc, max_ece=crit.max_ece or 0.09))

    cmp_cl = paired_race_clustered_comparison(races, (pc - yc) ** 2, (bc - yc) ** 2, lower_is_better=True)
    cmp_pc = paired_race_clustered_comparison(races, np.abs(y_lt - p_lt), np.abs(y_lt - b_ols), lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("compound_age_cliff_climatology", cmp_cl, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_underperforms_simple_baseline("expanding_ols_pace", cmp_pc, min_skill=0.03, require_ci=True))
    defects.extend(aud.check_group_overfitting(df, (pc - yc) ** 2, (bc - yc) ** 2))
    defects.extend(aud.check_regulation_era_deterioration(df, (pc - yc) ** 2, (bc - yc) ** 2, era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    ece_c = weighted_expected_calibration_error(yc, pc)
    cov_ok = bool(cov_info is not None and not (cov_info["ci95"][1] < band[0] or cov_info["ci95"][0] > band[1]))
    gates = [
        GateCheckResult("pi90_coverage_statistically_consistent_with_band", cov_ok, cov_info["ci95"] if cov_info else None, list(band)),
        GateCheckResult("cliff_ece_ceiling", ece_c <= (crit.max_ece or 0.09), ece_c, crit.max_ece),
        GateCheckResult("cliff_beats_baseline", bool(cmp_cl["ci95_strictly_beats_baseline"] and cmp_cl["relative_skill"] >= crit.min_skill_over_baseline), cmp_cl["relative_skill"], crit.min_skill_over_baseline),
        GateCheckResult("pace_beats_expanding_ols", bool(cmp_pc["ci95_strictly_beats_baseline"]), cmp_pc["relative_skill"], "> 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"cliff_brier": cmp_cl["model_mean"], "cliff_log_loss": round(log_loss_binary(yc, pc), 4), "stint_mae_s": cmp_pc["model_mean"]}, {"compound_age_cliff_climatology": cmp_cl, "expanding_ols_pace": cmp_pc}, {"cliff_ece": ece_c, "pi90_coverage_audit": cov_info}, {"cliff_probs_in_0_1": bool(np.all((pc >= 0.0) & (pc <= 1.0)))}, gates, defects, ["Real tyre cliffs are confounded by driver lift-and-coast, traffic, and track evolution."], meta)


def evaluate_opponent_pit_stop(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.OPPONENT_PIT_STOP.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, ["y_pitted", "p_pit", "base_p_pit"], meta.get("feature_cols"), "y_pitted", meta, holdout_ledger))
    y, yp, yb = df["y_pitted"].values.astype(float), df["p_pit"].values.astype(float), df["base_p_pit"].values.astype(float)
    races = df["race_id"].astype(str).values
    final_viol = int(np.sum((df["laps_remaining"].values.astype(int) <= 1) & (yp > 0.05)))
    if final_viol > 0:
        defects.append(DefectFinding("INV-M5-FINAL", "invariant_violation", DefectSeverity.HIGH, f"Non-trivial strategic pit probability (>0.05) predicted on {final_viol} final-lap rows."))

    defects.extend(aud.check_probability_calibration(y, yp, max_ece=crit.max_ece or 0.06))
    cmp = paired_race_clustered_comparison(races, (yp - y) ** 2, (yb - y) ** 2, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("compound_median_pit_window_kernel", cmp, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_group_overfitting(df, (yp - y) ** 2, (yb - y) ** 2))
    defects.extend(aud.check_regulation_era_deterioration(df, (yp - y) ** 2, (yb - y) ** 2, era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    ece_v = weighted_expected_calibration_error(y, yp)
    gates = [
        GateCheckResult("ece_ceiling", ece_v <= (crit.max_ece or 0.06), ece_v, crit.max_ece),
        GateCheckResult("final_lap_pit_guard", final_viol == 0, final_viol, 0),
        GateCheckResult("beats_median_window_skill", cmp["relative_skill"] >= crit.min_skill_over_baseline, cmp["relative_skill"], crit.min_skill_over_baseline),
        GateCheckResult("race_clustered_ci_beats_baseline", bool(cmp["ci95_strictly_beats_baseline"]), cmp["improvement_ci95"], "> 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"brier": cmp["model_mean"], "log_loss": round(log_loss_binary(y, yp), 4), "pit_event_rate": round(float(np.mean(y)), 4)}, {"compound_median_pit_window_kernel": cmp}, {"ece": ece_v, "cox": cox_calibration_slope_intercept(y, yp)}, {"final_lap_pit_violations": final_viol}, gates, defects, ["SC/VSC neutralizations create high-leverage pit events."], meta)


def evaluate_race_strategy_simulation(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.RACE_STRATEGY_SIMULATION.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["pred_win_prob", "pred_podium_prob", "pred_points_prob", "rps_model", "rps_static_baseline", "rps_uncoupled_baseline"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), None, meta, holdout_ledger))

    pw, pp, ppts = df["pred_win_prob"].values.astype(float), df["pred_podium_prob"].values.astype(float), df["pred_points_prob"].values.astype(float)
    ord_viol = int(np.sum((pw > pp + 1e-6) | (pp > ppts + 1e-6)))
    if ord_viol > 0:
        defects.append(DefectFinding("INV-M6-ORD", "invariant_violation", DefectSeverity.CRITICAL, f"Rank monotonicity P(win)<=P(podium)<=P(points) violated on {ord_viol} rows."))
    max_win_sum_err = max([abs(float(g["pred_win_prob"].sum()) - 1.0) for _, g in df.groupby("race_id")] or [0.0])
    if max_win_sum_err > 0.02:
        defects.append(DefectFinding("INV-M6-SUM", "invariant_violation", DefectSeverity.CRITICAL, f"Per-race win probabilities fail to sum to 1.0 (max err={max_win_sum_err:.4f}).", {"max_win_sum_err": round(max_win_sum_err, 5)}))

    y_win = (df["actual_rank_0idx"].values.astype(int) == 0).astype(float)
    defects.extend(aud.check_probability_calibration(y_win, pw, max_ece=crit.max_ece or 0.09))
    races = df["race_id"].astype(str).values
    rm, rs, ru = df["rps_model"].values.astype(float), df["rps_static_baseline"].values.astype(float), df["rps_uncoupled_baseline"].values.astype(float)
    cmp_stat = paired_race_clustered_comparison(races, rm, rs, lower_is_better=True)
    cmp_unc = paired_race_clustered_comparison(races, rm, ru, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("static_current_order", cmp_stat, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_underperforms_simple_baseline("uncoupled_pace_rollout", cmp_unc, min_skill=0.02, require_ci=True))
    defects.extend(aud.check_group_overfitting(df, rm, ru))
    defects.extend(aud.check_regulation_era_deterioration(df, rm, ru, era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    win_ece = weighted_expected_calibration_error(y_win, pw)
    gates = [
        GateCheckResult("win_le_podium_le_points", ord_viol == 0, ord_viol, 0),
        GateCheckResult("race_win_prob_conservation", max_win_sum_err <= 0.02, round(max_win_sum_err, 5), "<= 0.02"),
        GateCheckResult("win_prob_ece_ceiling", win_ece <= (crit.max_ece or 0.09), win_ece, crit.max_ece),
        GateCheckResult("beats_static_and_uncoupled_rps", bool(cmp_stat["ci95_strictly_beats_baseline"] and cmp_unc["ci95_strictly_beats_baseline"]), [cmp_stat["relative_skill"], cmp_unc["relative_skill"]], "both CI > 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"mean_rps": cmp_stat["model_mean"], "win_brier": round(brier_score(y_win, pw), 4)}, {"static_current_order": cmp_stat, "uncoupled_pace_rollout": cmp_unc}, {"win_ece": win_ece}, {"order_monotonicity_violations": ord_viol, "max_race_win_sum_error": round(max_win_sum_err, 5)}, gates, defects, ["Counterfactual strategy payoffs are unobserved; evaluation scores factual race-outcome RPS & calibration."], meta)


def evaluate_driver_constructor_separation(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.DRIVER_CONSTRUCTOR_SEPARATION.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["y_pace_residual_s", "pred_pace_residual_s", "base_raw_driver_s", "base_car_only_s"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), "y_pace_residual_s", meta, holdout_ledger))

    G = nx.Graph()
    for _, r in df[["driver_id", "constructor_id", "season"]].drop_duplicates().iterrows():
        G.add_edge(f"D::{r['driver_id']}", f"C::{r['constructor_id']}@{r['season']}")
    n_comps = nx.number_connected_components(G) if len(G) else 0
    if n_comps > 1:
        defects.append(DefectFinding("INV-M7-BIPARTITE", "identifiability_limitation", DefectSeverity.WARNING, f"Bipartite graph has {n_comps} disconnected components; cross-component attribution relies on prior variance ratios.", {"connected_components": n_comps}))

    y, yp, bd, bc = df["y_pace_residual_s"].values.astype(float), df["pred_pace_residual_s"].values.astype(float), df["base_raw_driver_s"].values.astype(float), df["base_car_only_s"].values.astype(float)
    races = df["race_id"].astype(str).values
    sq_m, sq_d, sq_c = (y - yp) ** 2, (y - bd) ** 2, (y - bc) ** 2
    cmp_d = paired_race_clustered_comparison(races, sq_m, sq_d, lower_is_better=True)
    cmp_c = paired_race_clustered_comparison(races, sq_m, sq_c, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("raw_driver_mean", cmp_d, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_underperforms_simple_baseline("car_season_only_mean", cmp_c, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_group_overfitting(df, sq_m, sq_c))
    defects.extend(aud.check_regulation_era_deterioration(df, sq_m, sq_c, era_boundary_season=int(meta.get("era_boundary_season", 2026)), max_skill_drop=crit.max_era_skill_drop))

    gates = [
        GateCheckResult("beats_raw_driver_mse", bool(cmp_d["ci95_strictly_beats_baseline"]), cmp_d["relative_skill"], f">= {crit.min_skill_over_baseline}"),
        GateCheckResult("beats_car_only_mse", bool(cmp_c["ci95_strictly_beats_baseline"]), cmp_c["relative_skill"], f">= {crit.min_skill_over_baseline}"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"rmse_s": round(rmse(y, yp), 4), "mae_s": round(mae(y, yp), 4), "rmse_ci95": race_clustered_bootstrap_ci(races, y, yp, rmse)}, {"raw_driver_mean": cmp_d, "car_season_only_mean": cmp_c}, {}, {"bipartite_connected_components": n_comps, "fully_connected_for_relative_fe": n_comps == 1}, gates, defects, ["Public timing cannot uniquely identify absolute driver ability vs car pace across disconnected teams."], meta)


def evaluate_championship_forecasting(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.CHAMPIONSHIP_FORECASTING.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["y_won_title", "p_title_model", "p_title_static_baseline", "pred_expected_pts", "y_final_pts"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), "y_won_title", meta, holdout_ledger))

    max_sum_err = max([abs(float(g["p_title_model"].sum()) - 1.0) for _, g in df.groupby(["race_id", "entity_type"])] or [0.0])
    if max_sum_err > 0.02:
        defects.append(DefectFinding("INV-M8-SUM", "invariant_violation", DefectSeverity.CRITICAL, f"Title probabilities fail to sum to 1.0 (max err={max_sum_err:.4f}).", {"max_sum_err": round(max_sum_err, 5)}))

    y, yp, yb = df["y_won_title"].values.astype(float), df["p_title_model"].values.astype(float), df["p_title_static_baseline"].values.astype(float)
    races = df["race_id"].astype(str).values
    defects.extend(aud.check_probability_calibration(y, yp, max_ece=crit.max_ece or 0.10))
    cmp = paired_race_clustered_comparison(races, (yp - y) ** 2, (yb - y) ** 2, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("static_standings_extrapolation", cmp, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))

    ece_v = weighted_expected_calibration_error(y, yp)
    gates = [
        GateCheckResult("title_prob_sum_conservation", max_sum_err <= 0.02, round(max_sum_err, 5), "<= 0.02"),
        GateCheckResult("title_ece_ceiling", ece_v <= (crit.max_ece or 0.10), ece_v, crit.max_ece),
        GateCheckResult("beats_static_standings_skill", cmp["relative_skill"] >= crit.min_skill_over_baseline, cmp["relative_skill"], crit.min_skill_over_baseline),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"title_brier": cmp["model_mean"], "final_points_mae": round(mae(df["y_final_pts"].values, df["pred_expected_pts"].values), 2)}, {"static_standings_extrapolation": cmp}, {"title_ece": ece_v}, {"max_title_prob_sum_error": round(max_sum_err, 5)}, gates, defects, ["Championship-level statistical power across a 5-season window is inherently low."], meta)


def evaluate_regulation_era_transfer(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.REGULATION_ERA_TRANSFER.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    num_cols = ["y_true", "p_transfer", "p_source_only", "p_target_only", "p_unweighted_pooled"]
    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, num_cols, meta.get("feature_cols"), "y_true", meta, holdout_ledger))
    if meta.get("validation_reused_for_calibration", False):
        defects.append(DefectFinding("INV-M9-VALREUSE", "holdout_contamination", DefectSeverity.CRITICAL, "Target validation partition was reused for both hyperparameter CV and temperature calibration."))

    y = df["y_true"].values.astype(float)
    pt, ps, pto, ppool = [df[c].values.astype(float) for c in ("p_transfer", "p_source_only", "p_target_only", "p_unweighted_pooled")]
    races = df["race_id"].astype(str).values
    defects.extend(aud.check_probability_calibration(y, pt, max_ece=crit.max_ece or 0.09))

    cmp_src = paired_race_clustered_comparison(races, (pt - y) ** 2, (ps - y) ** 2, lower_is_better=True)
    cmp_tgt = paired_race_clustered_comparison(races, (pt - y) ** 2, (pto - y) ** 2, lower_is_better=True)
    cmp_pool = paired_race_clustered_comparison(races, (pt - y) ** 2, (ppool - y) ** 2, lower_is_better=True)
    defects.extend(aud.check_underperforms_simple_baseline("source_only_zero_shot", cmp_src, min_skill=crit.min_skill_over_baseline, require_ci=crit.require_ci_beats_baseline))
    defects.extend(aud.check_underperforms_simple_baseline("target_only", cmp_tgt, min_skill=0.0, require_ci=False))
    defects.extend(aud.check_underperforms_simple_baseline("unweighted_pooled", cmp_pool, min_skill=0.0, require_ci=False))
    defects.extend(aud.check_group_overfitting(df, (pt - y) ** 2, (ps - y) ** 2))

    ece_v = weighted_expected_calibration_error(y, pt)
    gates = [
        GateCheckResult("ece_ceiling", ece_v <= (crit.max_ece or 0.09), ece_v, crit.max_ece),
        GateCheckResult("beats_source_only_ci", bool(cmp_src["ci95_strictly_beats_baseline"]), cmp_src["relative_skill"], f">= {crit.min_skill_over_baseline}"),
        GateCheckResult("beats_target_only_point", bool(cmp_tgt["point_beats_baseline"]), cmp_tgt["relative_skill"], "> 0"),
        GateCheckResult("beats_unweighted_pooled_point", bool(cmp_pool["point_beats_baseline"]), cmp_pool["relative_skill"], "> 0"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"target_holdout_brier": cmp_src["model_mean"], "target_holdout_log_loss": round(log_loss_binary(y, pt), 4)}, {"source_only_zero_shot": cmp_src, "target_only": cmp_tgt, "unweighted_pooled": cmp_pool}, {"ece": ece_v, "cox": cox_calibration_slope_intercept(y, pt)}, {"validation_isolation_clean": not bool(meta.get("validation_reused_for_calibration", False))}, gates, defects, ["Transfer gains depend on the magnitude of aerodynamic/Overtake-Mode concept shift across circuits."], meta)


def evaluate_anomaly_and_discovery(
    df: pd.DataFrame, model_id: str, model_version: str, provenance: str,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    fam = ModelFamily.ANOMALY_AND_DISCOVERY.value
    crit, meta, aud = ACCEPTANCE_CRITERIA[fam], (metadata or {}), AdversarialScientificAuditor()
    defects = validate_table_schema(df, fam)
    if defects:
        return _finalize_report(model_id, model_version, fam, df, provenance, {}, {}, {}, {}, [], defects, ["Schema validation failed."], meta)

    defects.extend(_common_adversarial_checks(aud, df, fam, model_id, model_version, ["p_value", "fdr_q_value", "flagged_model", "flagged_naive_baseline", "y_true_anomaly"], meta.get("feature_cols"), None, meta, holdout_ledger))
    fl_m, fl_b, yt, pvals = df["flagged_model"].values.astype(bool), df["flagged_naive_baseline"].values.astype(bool), df["y_true_anomaly"].values.astype(bool), df["p_value"].values.astype(float)

    def _stats(fl: np.ndarray) -> dict[str, Any]:
        tp, fp, fn = int(np.sum(fl & yt)), int(np.sum(fl & (~yt))), int(np.sum((~fl) & yt))
        return {"flagged_n": int(np.sum(fl)), "empirical_fdr": round(fp / max(1, tp + fp), 4), "precision": round(tp / max(1, tp + fp), 4) if (tp + fp) > 0 else 1.0, "recall": round(tp / max(1, tp + fn), 4) if (tp + fn) > 0 else 1.0}

    sm, sb = _stats(fl_m), _stats(fl_b)
    max_fdr = float(meta.get("max_empirical_fdr", 0.12))
    defects.extend(aud.check_false_statistical_discoveries(pvals, fl_m, y_true_anomaly=yt, used_multiple_testing_correction=bool(meta.get("used_multiple_testing_correction", True)), used_confirmation_split=bool(meta.get("used_confirmation_split", True)), max_empirical_fdr=max_fdr))
    if sm["empirical_fdr"] > sb["empirical_fdr"] + 1e-6:
        defects.append(DefectFinding("ADV-12-ANOM", "underperforms_simple_baseline", DefectSeverity.CRITICAL, f"Model empirical FDR ({sm['empirical_fdr']}) worse than naive baseline ({sb['empirical_fdr']})."))

    gates = [
        GateCheckResult("empirical_fdr_controlled", sm["empirical_fdr"] <= max_fdr, sm["empirical_fdr"], f"<= {max_fdr}"),
        GateCheckResult("fdr_beats_or_matches_naive", sm["empirical_fdr"] <= sb["empirical_fdr"], sm["empirical_fdr"], sb["empirical_fdr"]),
        GateCheckResult("recall_acceptable", sm["recall"] >= 0.70, sm["recall"], ">= 0.70"),
    ]
    return _finalize_report(model_id, model_version, fam, df, provenance, {"model_detection": sm}, {"naive_2sigma_or_unadjusted_p05": sb, "fdr_reduction": round(sb["empirical_fdr"] - sm["empirical_fdr"], 4)}, {}, {"negative_results_preserved": bool(meta.get("negative_results_preserved", True))}, gates, defects, ["Pair anomaly benchmarks with independent null simulations and manual telemetry adjudication."], meta)


EVALUATOR_DISPATCH = {
    ModelFamily.OVERTAKING_MULTI_HORIZON.value: evaluate_overtaking_multi_horizon,
    ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value: evaluate_competing_risks,
    ModelFamily.NEXT_LAP_TIME.value: evaluate_next_lap_time,
    ModelFamily.TYRE_DEGRADATION_AND_CLIFF.value: evaluate_tyre_degradation_and_cliff,
    ModelFamily.OPPONENT_PIT_STOP.value: evaluate_opponent_pit_stop,
    ModelFamily.RACE_STRATEGY_SIMULATION.value: evaluate_race_strategy_simulation,
    ModelFamily.DRIVER_CONSTRUCTOR_SEPARATION.value: evaluate_driver_constructor_separation,
    ModelFamily.CHAMPIONSHIP_FORECASTING.value: evaluate_championship_forecasting,
    ModelFamily.REGULATION_ERA_TRANSFER.value: evaluate_regulation_era_transfer,
    ModelFamily.ANOMALY_AND_DISCOVERY.value: evaluate_anomaly_and_discovery,
}


def _reserve_development_evaluation(
    family: str, model_id: str, version: str, df: pd.DataFrame,
    ledger: HoldoutIsolationLedger | None,
) -> DefectFinding | None:
    """Check race identity before reserving an observed scoring attempt."""
    if not isinstance(ledger, HoldoutIsolationLedger):
        return DefectFinding("ADV-02E", "holdout_tracking", DefectSeverity.CRITICAL,
                             "Observed evaluation requires a persistent holdout ledger before scoring.")
    if df is None or df.empty or not {"race_id", "season"}.issubset(df.columns):
        return DefectFinding("ADV-02F", "holdout_scope", DefectSeverity.CRITICAL,
                             "Observed evaluation has no verified season and race identity.")
    race_parts = df["race_id"].astype(str).str.extract(r"^(20\d{2})-(?:R)?(\d{1,2})$")
    years = pd.to_numeric(race_parts[0])
    rounds = pd.to_numeric(race_parts[1])
    if (years.isna().any() or rounds.isna().any()
            or not years.eq(pd.to_numeric(df["season"], errors="coerce")).all()
            or ("round_number" in df and not rounds.eq(pd.to_numeric(df["round_number"], errors="coerce")).all())):
        return DefectFinding("ADV-02F", "holdout_scope", DefectSeverity.CRITICAL,
                             "Observed evaluation contains missing or inconsistent race identities.")
    keys = set(zip(years.astype(int), rounds.astype(int)))
    if any(not permitted_race(year, round_number) for year, round_number in keys):
        return DefectFinding("ADV-02F", "holdout_scope", DefectSeverity.CRITICAL,
                             "Observed evaluation includes races outside the development allowlist.")
    race_ids = years.astype(int).astype(str) + "-" + rounds.astype(int).astype(str).str.zfill(2)
    canonical = pd.DataFrame({"race_id": race_ids})
    signature = compute_holdout_signature(canonical, np.arange(len(canonical)))
    try:
        reservation = ledger.record_touch(
            family, signature, model_id, version, race_ids=set(race_ids),
            max_allowed_touches=3, reserve_only=True,
        )
    except (sqlite3.Error, OSError):
        return DefectFinding("ADV-02E", "holdout_tracking", DefectSeverity.CRITICAL,
                             "Observed exposure could not be reserved in the persistent holdout ledger.")
    if reservation["limit_exceeded"]:
        return DefectFinding("ADV-02D", "repeated_holdout_usage", DefectSeverity.CRITICAL,
                             "Development holdout exposure cap reached. No scores were computed.", reservation)
    return None


def validate_model_predictions(
    model_family: str, df: pd.DataFrame, model_id: str, model_version: str,
    provenance: str = DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
    metadata: dict[str, Any] | None = None, holdout_ledger: HoldoutIsolationLedger | None = None,
) -> ModelValidationReport:
    if model_family not in EVALUATOR_DISPATCH:
        raise ValueError(f"Unsupported model_family={model_family!r}.")
    checked_metadata = dict(metadata or {})
    if provenance == DataProvenance.OBSERVED.value:
        blocker = _reserve_development_evaluation(model_family, model_id, model_version, df, holdout_ledger)
        if blocker is not None:
            return _finalize_report(
                model_id, model_version, model_family, pd.DataFrame(), DataProvenance.UNAVAILABLE.value,
                {}, {}, {}, {}, [], [blocker], ["Observed evaluation stopped before scoring."],
            )
        # The persistent reservation was made above. Per-family diagnostics
        # still check split overlap, without consuming a duplicate touch.
        holdout_ledger = None
    checked_metadata["_require_persistent_holdout"] = False
    return EVALUATOR_DISPATCH[model_family](df, model_id, model_version, provenance, metadata=checked_metadata, holdout_ledger=holdout_ledger)
