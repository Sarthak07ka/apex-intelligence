"""12-Category Adversarial Scientific Defect Detection Engine (Review-Hardened).

Addresses Independent Review Findings #2, #3, and #4:
- [ADV-10A] Era deterioration requires BOTH minimum practical effect size (`max_skill_drop`)
  AND race-clustered bootstrap significance (`ci95_low > 0` & `p_one < 0.05`) with minimum
  cluster power (`>= 3` races & `>= 30` rows per era).
- [ADV-07C] Interval coverage failures are evaluated using sample-size & race-cluster 95% CIs
  (`race_clustered_coverage_ci`) rather than arbitrary point thresholds alone:
    * 95% CI overlaps target band [0.84, 0.95] -> statistically consistent (no defect)
    * 95% CI strictly outside [0.84, 0.95] -> HIGH
    * 95% CI strictly below 0.78 or strictly above 0.97 with n >= 50 & clusters >= 3 -> CRITICAL
- [ADV-02D] Holdout ledger tracks both exact canonical signatures AND overlapping race subsets
  across process restarts, row permutations, and renamed CSV files.
"""
from __future__ import annotations
import math
from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import roc_auc_score
from sklearn.tree import DecisionTreeClassifier

from apex.validation.historical_splits import HoldoutIsolationLedger
from apex.validation.metrics_and_stats import (
    benjamini_hochberg_fdr, compute_psi, cox_calibration_slope_intercept,
    race_clustered_coverage_ci, race_clustered_era_skill_shift,
    weighted_expected_calibration_error,
)
from apex.validation.schemas import DefectFinding, DefectSeverity


FORBIDDEN_FUTURE_FEATURE_COLS = frozenset({
    "final_position", "future_lap_time", "next_lap_time_s", "future_pit_lap",
    "post_event_classification", "race_winner", "end_ts_s", "actual_overtake_lap",
    "future_sc_flag", "actual_completed_laps", "encounter_total_duration_s",
    "driver_dnf_flag_end_of_race", "final_stint_length", "actual_cliff_lap",
})

SURVIVORSHIP_FILTER_TAGS = frozenset({
    "completed_race_finishers_only", "exclude_future_dnf", "classified_finishers_only",
    "post_race_classified_only",
})

FUTURE_SELECTION_TAGS = frozenset({
    "min_future_encounter_duration", "known_overtake_laps_only", "exclude_short_stints_ex_post",
    "post_event_filtered", "future_sc_excluded",
})


class AdversarialScientificAuditor:
    """Model-agnostic 12-category scientific defect auditor."""

    # [ADV-01] Future information leakage
    def check_future_information_leakage(
        self,
        df: pd.DataFrame,
        feature_cols: list[str] | None = None,
        target_col: str | None = None,
        forecast_ts_col: str = "forecast_ts_s",
        outcome_ts_col: str = "outcome_ts_s",
        feature_ts_col: str = "feature_computed_at_ts",
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        fcols = list(feature_cols or [])

        bad_names = [
            c for c in fcols
            if c in FORBIDDEN_FUTURE_FEATURE_COLS or c.startswith("future_") or c.startswith("target_") or c.endswith("_post_event")
        ]
        if bad_names:
            findings.append(DefectFinding(
                "ADV-01A", "future_information_leakage", DefectSeverity.CRITICAL,
                f"Forbidden post-t0 feature columns present: {bad_names}",
                {"forbidden_columns": bad_names},
            ))

        if forecast_ts_col in df.columns and outcome_ts_col in df.columns:
            viol = int(np.sum(df[forecast_ts_col].values.astype(float) >= df[outcome_ts_col].values.astype(float)))
            if viol > 0:
                findings.append(DefectFinding(
                    "ADV-01B", "future_information_leakage", DefectSeverity.CRITICAL,
                    f"Causal order violated on {viol} rows: {forecast_ts_col} >= {outcome_ts_col}.",
                    {"violating_rows": viol},
                ))

        if feature_ts_col in df.columns and forecast_ts_col in df.columns:
            viol_f = int(np.sum(df[feature_ts_col].values.astype(float) > df[forecast_ts_col].values.astype(float) + 1e-6))
            if viol_f > 0:
                findings.append(DefectFinding(
                    "ADV-01C", "future_information_leakage", DefectSeverity.CRITICAL,
                    f"Post-event feature generation on {viol_f} rows: {feature_ts_col} > {forecast_ts_col}.",
                    {"violating_rows": viol_f},
                ))

        # Red-flag shortened race length leakage
        if {"lap_number", "scheduled_total_laps", "actual_completed_laps"}.issubset(df.columns):
            short = df["actual_completed_laps"] < df["scheduled_total_laps"]
            if short.any():
                sub = df[short]
                if "laps_remaining" in df.columns and (np.abs((sub["lap_number"] + sub["laps_remaining"]) - sub["actual_completed_laps"]) < 0.5).any():
                    findings.append(DefectFinding(
                        "ADV-01D", "future_information_leakage", DefectSeverity.CRITICAL,
                        "Completed-race length leakage: 'laps_remaining' uses actual shortened finish lap instead of scheduled race distance.",
                    ))
                if "lap_progress_ratio" in df.columns:
                    imp = sub["lap_number"] / np.maximum(1.0, sub["actual_completed_laps"])
                    if (np.abs(sub["lap_progress_ratio"] - imp) < 1e-3).any():
                        findings.append(DefectFinding(
                            "ADV-01E", "future_information_leakage", DefectSeverity.CRITICAL,
                            "Completed-race length leakage: 'lap_progress_ratio' divides by actual shortened finish lap.",
                        ))

        # Indirect linear, nonlinear (depth-2 stump), AND race-level aggregate target encoding proxy traps
        if target_col and target_col in df.columns and fcols and len(df) >= 30:
            y = df[target_col].values.astype(float)
            valid_y = np.isfinite(y)
            y_v = y[valid_y]
            is_bin = set(np.unique(y_v)).issubset({0.0, 1.0}) and len(np.unique(y_v)) == 2
            for c in fcols:
                if c not in df.columns or c == target_col:
                    continue
                x = pd.to_numeric(df[c], errors="coerce").values.astype(float)
                m = valid_y & np.isfinite(x)
                if int(np.sum(m)) < 30 or float(np.std(x[m])) < 1e-9 or float(np.std(y[m])) < 1e-9:
                    continue
                r_lin = abs(float(np.corrcoef(x[m], y[m])[0, 1]))
                rho, _ = stats.spearmanr(x[m], y[m])
                if r_lin > 0.96 or (not math.isnan(rho) and abs(float(rho)) > 0.95):
                    findings.append(DefectFinding(
                        "ADV-01F", "future_information_leakage", DefectSeverity.CRITICAL,
                        f"Direct/monotonic target proxy leakage suspected on '{c}' (|r|={r_lin:.4f}, |rho|={abs(float(rho)):.4f}).",
                        {"column": c, "abs_pearson": round(r_lin, 4), "abs_spearman": round(abs(float(rho)), 4)},
                    ))
                    continue

                # Check race-level target encoding leakage (feature constant within each race & r > 0.95 with race target mean!)
                if "race_id" in df.columns and df["race_id"].nunique() >= 4:
                    sub_r = df.loc[m, ["race_id"]].copy()
                    sub_r["_x"] = x[m]; sub_r["_y"] = y[m]
                    within_sd = float(sub_r.groupby("race_id")["_x"].std().fillna(0.0).mean())
                    if within_sd < 1e-6:
                        g_means = sub_r.groupby("race_id")[["_x", "_y"]].mean()
                        if float(g_means["_x"].std()) > 1e-9 and float(g_means["_y"].std()) > 1e-9:
                            r_race = abs(float(np.corrcoef(g_means["_x"].values, g_means["_y"].values)[0, 1]))
                            if r_race > 0.95:
                                findings.append(DefectFinding(
                                    "ADV-01H", "future_information_leakage", DefectSeverity.CRITICAL,
                                    f"Race-level aggregate target-encoding leakage detected on '{c}' (constant within race, |r|={r_race:.4f} with race outcome mean).",
                                    {"column": c, "race_mean_abs_corr": round(r_race, 4)},
                                ))
                                continue

                if is_bin:
                    mid = int(np.sum(m)) // 2
                    xm, ym = x[m].reshape(-1, 1), y[m].astype(int)
                    if len(np.unique(ym[:mid])) == 2 and len(np.unique(ym[mid:])) == 2:
                        stump = DecisionTreeClassifier(max_depth=2, random_state=42).fit(xm[:mid], ym[:mid])
                        auc = float(roc_auc_score(ym[mid:], stump.predict_proba(xm[mid:])[:, 1]))
                        if auc > 0.985 or auc < 0.015:
                            findings.append(DefectFinding(
                                "ADV-01G", "future_information_leakage", DefectSeverity.CRITICAL,
                                f"Nonlinear indirect target proxy leakage suspected on '{c}' (depth-2 stump AUC={auc:.4f}).",
                                {"column": c, "stump_auc": round(auc, 4)},
                            ))
        return findings

    # [ADV-02] Holdout contamination & persistent/subset repeated holdout usage
    def check_holdout_contamination_and_reuse(
        self,
        train_races: set[str] | None = None,
        cal_races: set[str] | None = None,
        test_races: set[str] | None = None,
        holdout_signature: str | None = None,
        holdout_ledger: HoldoutIsolationLedger | None = None,
        model_family: str = "",
        model_id: str = "",
        model_version: str = "",
        max_holdout_touches: int = 3,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        if train_races and test_races and (train_races & test_races):
            findings.append(DefectFinding("ADV-02A", "holdout_contamination", DefectSeverity.CRITICAL, f"Race-level contamination between train and holdout: {sorted(train_races & test_races)[:5]}", {"overlap_races": sorted(train_races & test_races)}))
        if cal_races and test_races and (cal_races & test_races):
            findings.append(DefectFinding("ADV-02B", "holdout_contamination", DefectSeverity.CRITICAL, f"Calibration split overlaps with holdout races: {sorted(cal_races & test_races)[:5]}", {"overlap_races": sorted(cal_races & test_races)}))
        if train_races and cal_races and (train_races & cal_races):
            findings.append(DefectFinding("ADV-02C", "holdout_contamination", DefectSeverity.CRITICAL, f"Training split overlaps with calibration races: {sorted(train_races & cal_races)[:5]}", {"overlap_races": sorted(train_races & cal_races)}))
        if holdout_ledger is not None and holdout_signature:
            rec = holdout_ledger.record_touch(
                model_family, holdout_signature, model_id, model_version,
                race_ids=test_races, max_allowed_touches=max_holdout_touches,
            )
            if rec["limit_exceeded"]:
                findings.append(DefectFinding(
                    "ADV-02D", "repeated_holdout_usage", DefectSeverity.CRITICAL,
                    f"Holdout '{holdout_signature}' exceeded reuse limit (effective_touch={rec['effective_touch_number']}, max={max_holdout_touches}, overused_races={rec['overused_races'][:5]}).",
                    rec,
                ))
        return findings

    # [ADV-03] Survivorship bias
    def check_survivorship_bias(
        self, df: pd.DataFrame, filter_tags: list[str] | None = None,
        dnf_col: str = "is_dnf", race_col: str = "race_id", min_races_for_attrition_check: int = 8,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        bad_tags = [t for t in (filter_tags or []) if t.lower() in SURVIVORSHIP_FILTER_TAGS or "finisher" in t.lower()]
        if bad_tags:
            findings.append(DefectFinding("ADV-03A", "survivorship_bias", DefectSeverity.CRITICAL, f"Post-race survivorship filter tags detected: {bad_tags}", {"filter_tags": bad_tags}))
        if dnf_col in df.columns and race_col in df.columns:
            n_races = int(df[race_col].nunique())
            dnf_rate = float(np.mean(df[dnf_col].values.astype(float) > 0))
            if n_races >= min_races_for_attrition_check and dnf_rate < 0.005:
                findings.append(DefectFinding("ADV-03B", "survivorship_bias", DefectSeverity.HIGH, f"Anomalously low DNF rate ({dnf_rate:.4f}) across {n_races} races; suspect retired cars were dropped.", {"n_races": n_races, "dnf_rate": round(dnf_rate, 5)}))
        return findings

    # [ADV-04] Future-conditioned sample selection
    def check_future_conditioned_selection(
        self, df: pd.DataFrame, filter_tags: list[str] | None = None,
        target_col: str | None = None, selection_indicator_col: str | None = None,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        bad_tags = [t for t in (filter_tags or []) if t.lower() in FUTURE_SELECTION_TAGS or "future" in t.lower() or "post_event" in t.lower()]
        if bad_tags:
            findings.append(DefectFinding("ADV-04A", "future_conditioned_selection", DefectSeverity.CRITICAL, f"Future-conditioned sample selection filters detected: {bad_tags}", {"filter_tags": bad_tags}))
        if selection_indicator_col and target_col and selection_indicator_col in df.columns and target_col in df.columns:
            s, y = df[selection_indicator_col].values.astype(float), df[target_col].values.astype(float)
            m = np.isfinite(s) & np.isfinite(y)
            if int(np.sum(m)) >= 30 and float(np.std(s[m])) > 1e-6 and float(np.std(y[m])) > 1e-6:
                r = abs(float(np.corrcoef(s[m], y[m])[0, 1]))
                if r > 0.25:
                    findings.append(DefectFinding("ADV-04B", "future_conditioned_selection", DefectSeverity.CRITICAL, f"Sample inclusion indicator '{selection_indicator_col}' strongly correlated with outcome '{target_col}' (|r|={r:.3f}).", {"abs_corr": round(r, 4)}))
        return findings

    # [ADV-05] Incorrect censoring
    def check_censoring_integrity(
        self, df: pd.DataFrame, cause_col: str = "event_cause",
        valid_causes: tuple[str, ...] = ("PASS_CONVERTED", "DEFENDED_RETAINED", "PIT_STOP_ABORT", "SC_OR_INCIDENT_ABORT", "CENSORED"),
        used_ipcw: bool = True, dropped_censored_rows: bool = False,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        if dropped_censored_rows:
            findings.append(DefectFinding("ADV-05A", "incorrect_censoring", DefectSeverity.CRITICAL, "Right-censored observations were dropped instead of retained in risk set / IPCW-weighted."))
        if cause_col in df.columns:
            unknown = sorted(set(df[cause_col].dropna().astype(str).unique()) - set(valid_causes))
            if unknown:
                findings.append(DefectFinding("ADV-05B", "incorrect_censoring", DefectSeverity.CRITICAL, f"Unrecognized competing-risk/censoring labels present: {unknown}", {"unknown_labels": unknown}))
            cens_rate = float(np.mean(df[cause_col].astype(str) == "CENSORED"))
            if cens_rate > 0.05 and not used_ipcw:
                findings.append(DefectFinding("ADV-05C", "incorrect_censoring", DefectSeverity.CRITICAL, f"Right-censoring rate is {cens_rate:.2%} (>5%) without IPCW weighting.", {"censoring_rate": round(cens_rate, 4)}))
        return findings

    # [ADV-06] Overfitting to individual circuits, drivers, or seasons
    def check_group_overfitting(
        self, df: pd.DataFrame, model_losses: np.ndarray, baseline_losses: np.ndarray,
        group_cols: tuple[str, ...] = ("circuit_id", "driver_id", "season"), min_group_rows: int = 12,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        ml, bl = np.asarray(model_losses, dtype=float), np.asarray(baseline_losses, dtype=float)
        overall_imp = float(np.mean(bl - ml))
        for gcol in group_cols:
            if gcol not in df.columns:
                continue
            gvals = df[gcol].astype(str).values
            uniq = [g for g in np.unique(gvals) if int(np.sum(gvals == g)) >= min_group_rows]
            if len(uniq) < 3:
                continue
            group_imps = {g: float(np.mean((bl - ml)[gvals == g])) for g in uniq}
            best_g = max(group_imps, key=lambda k: group_imps[k])
            best_imp = group_imps[best_g]
            other_imps = [v for k, v in group_imps.items() if k != best_g]
            rest_imp = float(np.mean((bl - ml)[gvals != best_g]))
            frac_neg = float(np.mean([v <= 0.0 for v in group_imps.values()]))

            if (overall_imp > 1e-6 and rest_imp <= 0.0) or (best_imp > 0.04 and (best_imp - float(np.median(other_imps))) > 0.08 and rest_imp <= 0.0):
                findings.append(DefectFinding(
                    f"ADV-06_{gcol.upper()}", "group_overfitting", DefectSeverity.HIGH,
                    f"Skill over baseline collapses (remaining imp={rest_imp:.4f}) once single best {gcol}='{best_g}' (imp={best_imp:.4f}) is removed.",
                    {"group_col": gcol, "dominant_group": best_g, "dominant_group_imp": round(best_imp, 5), "remaining_imp": round(rest_imp, 5)},
                ))
            elif overall_imp > 1e-6 and frac_neg > 0.50:
                findings.append(DefectFinding(
                    f"ADV-06B_{gcol.upper()}", "group_overfitting", DefectSeverity.HIGH,
                    f"Model underperforms baseline on {frac_neg:.0%} of {gcol} strata despite positive aggregate mean.",
                    {"group_col": gcol, "fraction_worse_than_baseline": round(frac_neg, 3)},
                ))
        return findings

    # [ADV-07] Misleading confidence / prediction intervals (Review Finding #3: Sample-size & cluster-uncertainty aware!)
    def check_misleading_confidence_intervals(
        self,
        reported_ci: tuple[float | None, float | None] | None = None,
        n_race_clusters: int | None = None,
        pi90_hits: np.ndarray | None = None,
        race_ids: np.ndarray | None = None,
        pi90_band: tuple[float, float] = (0.84, 0.95),
        severe_band: tuple[float, float] = (0.78, 0.97),
    ) -> tuple[list[DefectFinding], dict[str, Any] | None]:
        findings: list[DefectFinding] = []
        if reported_ci is not None and reported_ci[0] is not None and reported_ci[1] is not None:
            lo, hi = float(reported_ci[0]), float(reported_ci[1])
            if abs(hi - lo) < 1e-9:
                findings.append(DefectFinding("ADV-07A", "misleading_confidence_interval", DefectSeverity.CRITICAL, f"Degenerate zero-width confidence interval [{lo}, {hi}] reported.", {"ci": [lo, hi]}))
            if n_race_clusters is not None and n_race_clusters < 2:
                findings.append(DefectFinding("ADV-07B", "misleading_confidence_interval", DefectSeverity.CRITICAL, f"Non-null cluster CI [{lo}, {hi}] reported with only {n_race_clusters} race cluster(s).", {"ci": [lo, hi], "race_clusters": n_race_clusters}))

        cov_info = None
        if pi90_hits is not None and len(pi90_hits) > 0:
            cov_info = race_clustered_coverage_ci(pi90_hits, race_ids=race_ids)
            c_lo, c_hi = cov_info["ci95"]
            pt = cov_info["coverage"]
            n_eff = cov_info["n"]
            n_cl = cov_info["race_clusters"]
            # Statistically outside severe bounds AND sufficient power -> CRITICAL
            severely_under = (c_hi < severe_band[0])
            severely_over = (c_lo > severe_band[1])
            stat_outside_target = (c_hi < pi90_band[0]) or (c_lo > pi90_band[1])

            if (severely_under or severely_over) and n_eff >= 50 and (race_ids is None or n_cl >= 3):
                findings.append(DefectFinding(
                    "ADV-07C_SEVERE", "misleading_confidence_interval", DefectSeverity.CRITICAL,
                    f"Severe PI90 coverage failure established beyond sampling uncertainty: coverage={pt:.4f}, 95% CI=[{c_lo:.4f}, {c_hi:.4f}] strictly outside severe bounds {list(severe_band)} (n={n_eff}, races={n_cl}).",
                    {**cov_info, "target_band": list(pi90_band), "severe_band": list(severe_band)},
                ))
            elif stat_outside_target:
                findings.append(DefectFinding(
                    "ADV-07C", "misleading_confidence_interval", DefectSeverity.HIGH,
                    f"Empirical PI90 coverage ({pt:.4f}, 95% CI=[{c_lo:.4f}, {c_hi:.4f}]) lies strictly outside acceptable calibration band {list(pi90_band)}.",
                    {**cov_info, "target_band": list(pi90_band)},
                ))
        return findings, cov_info

    # [ADV-08] Incorrect probability calibration
    def check_probability_calibration(
        self, y_true: np.ndarray, y_prob: np.ndarray, max_ece: float = 0.09, weights: np.ndarray | None = None,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        yt, yp = np.asarray(y_true, dtype=float), np.asarray(y_prob, dtype=float)
        if np.any((yp < -1e-9) | (yp > 1.0 + 1e-9)):
            findings.append(DefectFinding("ADV-08A", "probability_calibration", DefectSeverity.CRITICAL, "Predicted probabilities fall outside [0, 1].", {"min_p": round(float(np.min(yp)), 5), "max_p": round(float(np.max(yp)), 5)}))
            return findings
        ece = weighted_expected_calibration_error(yt, yp, weights=weights)
        if ece > max_ece:
            findings.append(DefectFinding("ADV-08B", "probability_calibration", DefectSeverity.CRITICAL if ece > max_ece * 1.5 else DefectSeverity.HIGH, f"Expected Calibration Error ({ece:.4f}) exceeds ceiling ({max_ece:.4f}).", {"ece": ece, "max_ece": max_ece}))
        if weights is None:
            cox = cox_calibration_slope_intercept(yt, yp)
            if cox["slope"] is not None and (cox["slope"] < 0.60 or cox["slope"] > 1.55):
                findings.append(DefectFinding("ADV-08C", "probability_calibration", DefectSeverity.HIGH, f"Severe Cox calibration slope distortion (slope={cox['slope']}, ideal=1.0).", cox))
        catastrophic = int(np.sum(((yp > 0.99) & (yt == 0)) | ((yp < 0.01) & (yt == 1))))
        if catastrophic >= max(3, int(0.03 * len(yt))):
            findings.append(DefectFinding("ADV-08D", "probability_calibration", DefectSeverity.HIGH, f"{catastrophic} catastrophically overconfident wrong predictions (p>0.99 or p<0.01).", {"catastrophic_count": catastrophic}))
        return findings

    # [ADV-09] False statistical discoveries
    def check_false_statistical_discoveries(
        self, p_values: np.ndarray, flagged_mask: np.ndarray, y_true_anomaly: np.ndarray | None = None,
        used_multiple_testing_correction: bool = True, used_confirmation_split: bool = True, max_empirical_fdr: float = 0.12,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        if not used_multiple_testing_correction:
            findings.append(DefectFinding("ADV-09A", "false_statistical_discoveries", DefectSeverity.CRITICAL, "Multiple-hypothesis testing performed without FDR/FWER correction."))
        if not used_confirmation_split:
            findings.append(DefectFinding("ADV-09B", "false_statistical_discoveries", DefectSeverity.HIGH, "Discovery findings were not verified on an independent confirmation split."))
        fl = np.asarray(flagged_mask, dtype=bool)
        if y_true_anomaly is not None and int(np.sum(fl)) > 0:
            yt = np.asarray(y_true_anomaly, dtype=bool)
            fp = int(np.sum(fl & (~yt)))
            emp_fdr = fp / max(1, int(np.sum(fl)))
            if emp_fdr > max_empirical_fdr:
                findings.append(DefectFinding("ADV-09C", "false_statistical_discoveries", DefectSeverity.CRITICAL, f"Empirical False Discovery Rate ({emp_fdr:.4f}) exceeds ceiling ({max_empirical_fdr:.4f}).", {"empirical_fdr": round(emp_fdr, 4), "false_positives": fp, "total_flagged": int(np.sum(fl))}))
        elif len(p_values) >= 20 and int(np.sum(fl)) > 0:
            unjust = int(np.sum(fl & (benjamini_hochberg_fdr(p_values) > 0.10)))
            if unjust > 0:
                findings.append(DefectFinding("ADV-09D", "false_statistical_discoveries", DefectSeverity.CRITICAL, f"{unjust} flagged discoveries fail BH-FDR q <= 0.10.", {"unjustified_flags": unjust}))
        return findings

    # [ADV-10] Regulation-era deterioration (Review Finding #2: Race-Clustered CI + Practical Effect + Power!)
    def check_regulation_era_deterioration(
        self,
        df: pd.DataFrame,
        model_losses: np.ndarray,
        baseline_losses: np.ndarray,
        feature_cols: list[str] | None = None,
        era_boundary_season: int = 2026,
        max_skill_drop: float = 0.10,
        max_psi: float = 0.25,
        min_clusters_per_era: int = 3,
        seed: int = 42,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        if "season" not in df.columns or "race_id" not in df.columns:
            return findings
        pre = df["season"].astype(int).values < era_boundary_season
        post = df["season"].astype(int).values >= era_boundary_season
        if int(np.sum(pre)) == 0 or int(np.sum(post)) == 0:
            return findings

        ml, bl = np.asarray(model_losses, dtype=float), np.asarray(baseline_losses, dtype=float)
        races = df["race_id"].astype(str).values
        shift = race_clustered_era_skill_shift(
            races[pre], ml[pre], bl[pre], races[post], ml[post], bl[post],
            min_clusters_per_era=min_clusters_per_era, seed=seed,
        )
        if not shift["sufficient_power"]:
            # Do NOT raise false HIGH alarm when cluster power is too small; emit informational WARNING only if post skill <= 0
            if shift["post_era_skill"] <= 0.0 and shift["post_n"] >= 20:
                findings.append(DefectFinding(
                    "ADV-10_LOWPOWER", "regulation_era_deterioration", DefectSeverity.WARNING,
                    f"Post-{era_boundary_season} point skill <= 0 ({shift['post_era_skill']:.4f}), but race-cluster power is insufficient ({shift['pre_races']} pre / {shift['post_races']} post races; need >= {min_clusters_per_era} each).",
                    shift,
                ))
        else:
            # Flag HIGH deterioration ONLY when BOTH practical drop (> max_skill_drop OR post skill <= 0)
            # AND race-clustered statistical significance (CI95 lower bound > 0 & one-sided p < 0.05) hold!
            practical_drop = (shift["skill_drop"] > max_skill_drop) or (shift["post_era_skill"] <= 0.0)
            if practical_drop and shift["statistically_significant_drop"]:
                findings.append(DefectFinding(
                    "ADV-10A", "regulation_era_deterioration", DefectSeverity.HIGH,
                    f"Statistically significant post-{era_boundary_season} deterioration: skill fell from {shift['pre_era_skill']:.4f} to {shift['post_era_skill']:.4f} (drop={shift['skill_drop']:.4f}, 95% CI={shift['drop_ci95']}, p={shift['one_sided_p_value']}).",
                    shift,
                ))

        for c in (feature_cols or []):
            if c in df.columns:
                psi = compute_psi(df.loc[pre, c].values, df.loc[post, c].values)
                if psi > max_psi:
                    findings.append(DefectFinding(
                        f"ADV-10B_{c}", "regulation_era_deterioration", DefectSeverity.WARNING,
                        f"Major covariate shift across {era_boundary_season} era boundary on '{c}' (PSI={psi:.4f} > {max_psi}).",
                        {"feature": c, "psi": psi},
                    ))
        return findings

    # [ADV-11] Missing telemetry & unreliable observations
    def check_missing_telemetry_and_unreliability(
        self, df: pd.DataFrame, numeric_cols: list[str], max_missing_frac: float = 0.05,
        abstained_col: str = "abstained", completeness_col: str = "telemetry_completeness",
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        present = [c for c in numeric_cols if c in df.columns]
        if not present:
            return findings
        vals = df[present].apply(pd.to_numeric, errors="coerce").values.astype(float)
        col_bad = {present[j]: float(np.mean(~np.isfinite(vals[:, j]))) for j in range(len(present))}
        worst_c = max(col_bad, key=lambda k: col_bad[k])
        row_bad = float(np.mean(np.any(~np.isfinite(vals), axis=1)))
        if col_bad[worst_c] > max_missing_frac or row_bad > max_missing_frac:
            findings.append(DefectFinding(
                "ADV-11A", "missing_telemetry", DefectSeverity.CRITICAL,
                f"Non-finite/missing observation rate exceeds ceiling ({max_missing_frac:.2%}): worst column '{worst_c}'={col_bad[worst_c]:.2%}, affected rows={row_bad:.2%}.",
                {"worst_column": worst_c, "worst_column_missing_frac": round(col_bad[worst_c], 4), "affected_row_frac": round(row_bad, 4)},
            ))
        if completeness_col in df.columns and abstained_col in df.columns:
            viol = int(np.sum((df[completeness_col].values.astype(float) < 0.75) & (df[abstained_col].values.astype(int) == 0)))
            if viol > 0:
                findings.append(DefectFinding("ADV-11B", "unreliable_observations_no_abstention", DefectSeverity.CRITICAL, f"Model emitted active predictions on {viol} rows with telemetry completeness < 0.75 instead of abstaining.", {"unabstained_low_completeness_rows": viol}))
        return findings

    # [ADV-12] Sophisticated model underperforms strong simple baseline
    def check_underperforms_simple_baseline(
        self, baseline_name: str, paired_comparison: dict[str, Any], min_skill: float = 0.0, require_ci: bool = True,
    ) -> list[DefectFinding]:
        findings: list[DefectFinding] = []
        if not paired_comparison.get("point_beats_baseline", False):
            findings.append(DefectFinding(f"ADV-12A_{baseline_name}", "underperforms_simple_baseline", DefectSeverity.CRITICAL, f"Candidate model underperforms simpler baseline '{baseline_name}' (model={paired_comparison['model_mean']}, baseline={paired_comparison['baseline_mean']}).", paired_comparison))
        elif paired_comparison.get("relative_skill", 0.0) < min_skill:
            findings.append(DefectFinding(f"ADV-12B_{baseline_name}", "underperforms_simple_baseline", DefectSeverity.HIGH, f"Relative skill ({paired_comparison['relative_skill']:.4f}) over '{baseline_name}' below threshold ({min_skill:.4f}).", paired_comparison))
        elif require_ci and paired_comparison.get("status") == "VALID_RACE_CLUSTER_COMPARISON" and not paired_comparison.get("ci95_strictly_beats_baseline", False):
            findings.append(DefectFinding(f"ADV-12C_{baseline_name}", "underperforms_simple_baseline", DefectSeverity.HIGH, f"Race-clustered 95% CI {paired_comparison['improvement_ci95']} over '{baseline_name}' includes zero.", paired_comparison))
        return findings
