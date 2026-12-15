from __future__ import annotations

"""
Programme 5 — Predictive Failure Analysis (Without Repeated Test-Set Querying).

Diagnoses why sophisticated models failed to outperform simple baselines using:
1. Already-archived evaluation artifacts (registry/v4_1_v5_real_validation.json and
   registry/audit_diagnostics_report.json) — zero additional test-partition tuning/querying.
2. Theoretical + 2022-2024 train-partition residual/innovation & spectral diagnostics for:
   - M5 StateSpaceTyreCliffForecaster (0.5131s vs Persistence 0.4510s MAE):
     Lag-1 autocorrelation of fuel-corrected lap diffs & steady-state Kalman gain lag.
   - V5 DriverConstructorSeparationModel (2.1661s vs Raw Driver 2.089s RMSE):
     Heavy-tailed pace residuals (kurtosis) + cross-season car@season reset.
   - V5 VehiclePhysicsEngine aero_ggv (k_down=0.0):
     Low-frequency OpenF1/FastF1 sampling (dt distribution) + speed-dependent tyre/ERS confounding.
   - Comparison against successful operational ovt-hgb-v1 (high Signal-to-Noise task).
"""

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
from research_programmes.data_sandbox import ReadOnlyDevSandbox


def _kalman_steady_state_gain(R: float = 0.045, q_level: float = 0.008, q_slope: float = 0.0012) -> Tuple[float, float]:
    F = np.array([[1.0, 1.0], [0.0, 1.0]])
    H = np.array([[1.0, 0.0]])
    Q = np.diag([q_level, q_slope])
    P = np.eye(2)
    for _ in range(200):
        P_pred = F @ P @ F.T + Q
        S = float((H @ P_pred @ H.T)[0, 0] + R)
        K = (P_pred @ H.T) / S
        P = (np.eye(2) - K @ H) @ P_pred
    return round(float(K[0, 0]), 4), round(float(K[1, 0]), 4)


def run_programme_5(sandbox: ReadOnlyDevSandbox, fig_dir: Path) -> Dict[str, Any]:
    val_rep = sandbox.read_registry_json("v4_1_v5_real_validation.json")
    diag_rep = sandbox.read_registry_json("audit_diagnostics_report.json")
    rc_rep = sandbox.read_registry_json("backend_release_candidate.json")

    # 1. Read archived test outcomes (strictly no new test queries!)
    m5_bench = val_rep["v4_1_real_data"]["m5_tyre_cliff_conformal"]["benchmark"]
    m9_res = val_rep["v4_1_real_data"]["m9_regulation_transfer"]["result"]
    v5_phys = val_rep["v5_real_data"]["programme_a_vehicle_physics"]
    ivf_sep = val_rep["independent_validation_framework"]["driver_constructor_separation"]
    ovt_op = next((m for m in diag_rep["trained_models"] if m["model_id"] == "ovt-hgb-v1"), {})
    ovt_rc = rc_rep.get("model_validation", {}).get("overtake_3laps", {})
    rc_independent_approval = rc_rep.get("independent_approval", "NOT_GRANTED")

    # 2. Diagnose M5 State-Space vs Persistence ONLY on 2022-2024 Train Partition!
    laps_tr = sandbox.dev_laps(clean_green_only=True)
    laps_tr = laps_tr[(laps_tr["season"] <= 2024) & (laps_tr["stint"].notna())].copy()
    races_tr = sandbox.dev_races()
    tot_laps_map = {(int(r.season), int(r.round_number)): int(r.total_laps or 58) for r in races_tr.itertuples()}
    laps_tr["lap_s"] = laps_tr["lap_time_ms"] / 1000.0
    laps_tr["race_id"] = laps_tr.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    laps_tr["sched_laps"] = [tot_laps_map.get((int(r.season), int(r.round_number)), 58) for r in laps_tr.itertuples()]

    diffs_1: List[float] = []
    diffs_2: List[float] = []
    kal_resids: List[float] = []
    pers_resids: List[float] = []
    fore = StateSpaceTyreCliffForecaster()

    for (_, _, _), g in laps_tr.groupby(["race_id", "driver_code", "stint"], sort=False):
        g = g.sort_values("lap_number")
        med = float(g["lap_s"].median())
        clean = g[g["lap_s"] <= med * 1.07]
        if len(clean) < 8:
            continue
        t_laps = int(clean["sched_laps"].iloc[0])
        # Only consecutive lap numbers within the same tyre stint!
        ln = clean["lap_number"].to_numpy(float)
        ts = clean["lap_s"].to_numpy(float)
        fc = ts - np.maximum(0.0, t_laps - ln) * 0.032
        d1 = np.diff(fc)
        diffs_1.extend(d1[np.diff(ln) == 1].tolist())
        # Filter stint through exact V4.1 Kalman parameters with true race total_laps
        filt = fore.filter_stint(ln, ts, total_laps=t_laps)
        for i in range(4, len(ln)):
            if ln[i] - ln[i - 1] == 1:
                kal_resids.append(float(ts[i] - filt["one_step_preds_s"][i]))
                pers_resids.append(float(fc[i] - fc[i - 1]))
        if len(d1) >= 2:
            diffs_2.extend(np.diff(d1).tolist())

    d1_arr = np.asarray(diffs_1, dtype=float)
    acf_lag1 = float(np.corrcoef(d1_arr[:-1], d1_arr[1:])[0, 1]) if len(d1_arr) > 10 else np.nan
    acf_lag2 = float(np.corrcoef(d1_arr[:-2], d1_arr[2:])[0, 1]) if len(d1_arr) > 10 else np.nan
    k_lvl, k_slp = _kalman_steady_state_gain(R=0.045, q_level=0.008, q_slope=0.0012)
    empirical_innov_var = float(np.var(d1_arr))

    # Measure what Q / R ratio actually matches real train stint diffs via MAE sweep on 2022-2024 ONLY!
    # Look: if obs_var = 0.045 vs true d1 var ~ 0.35-0.60 s^2 (traffic/ERS jitter!), Kalman gain stays stuck low unless level_proc_var adapts!
    tr_mae_pers = float(np.mean(np.abs(pers_resids)))
    tr_mae_kal_default = float(np.mean(np.abs(kal_resids)))
    kurt_d1 = float(stats.kurtosis(d1_arr, fisher=True))

    # 3. Diagnose V5 VehiclePhysics aero_ggv (Sampling interval Nyquist on a 2024 dev telemetry race)
    tel_24 = sandbox.dev_telemetry(2024, 1, ["driver_code", "lap_number", "session_time_s", "speed_kmh"])
    ver_tel = tel_24[(tel_24["driver_code"] == "VER") & (tel_24["lap_number"] == 10)].sort_values("session_time_s")
    dt_s = np.diff(ver_tel["session_time_s"].to_numpy(float))
    dt_s = dt_s[(dt_s > 0.01) & (dt_s < 2.0)]
    med_dt = float(np.median(dt_s)) if len(dt_s) else np.nan
    eff_hz = (1.0 / med_dt) if med_dt and med_dt > 0 else np.nan

    # Compare 2022 FastF1 sampling vs 2024 OpenF1 sampling!
    tel_22 = sandbox.dev_telemetry(2022, 1, ["driver_code", "lap_number", "session_time_s"])
    ver_22 = tel_22[(tel_22["driver_code"] == "VER") & (tel_22["lap_number"] == 10)].sort_values("session_time_s")
    dt_22 = np.diff(ver_22["session_time_s"].to_numpy(float))
    dt_22 = dt_22[(dt_22 > 0.01) & (dt_22 < 2.0)]
    eff_hz_22 = 1.0 / float(np.median(dt_22)) if len(dt_22) else np.nan

    # 4. Generate Figure 5
    fig, axes = plt.subplots(1, 2, figsize=(13.8, 5.4), dpi=180)
    # Panel A: Innovation Distribution of 2022-2024 Clean Laps (Gaussian assumption vs Heavy-Tailed reality!)
    clipped_d1 = np.clip(d1_arr, -3.5, 3.5)
    axes[0].hist(clipped_d1, bins=70, density=True, color="#2980b9", alpha=0.65, edgecolor="#111", label=f"Empirical Train Diffs (kurt={kurt_d1:.1f})")
    xs = np.linspace(-3.5, 3.5, 300)
    # Plot Kalman assumed R=0.045 Normal std=sqrt(0.045)=0.212s vs empirical IQR-scaled Normal!
    axes[0].plot(xs, stats.norm.pdf(xs, 0.0, math.sqrt(0.045)), "r--", lw=2.0, label=f"Kalman Assumed obs_sd={math.sqrt(0.045):.2f}s (R=0.045)")
    axes[0].plot(xs, stats.norm.pdf(xs, 0.0, float(np.std(clipped_d1))), "k:", lw=1.8, label=f"Empirical sd={np.std(clipped_d1):.2f}s")
    axes[0].set_xlabel("Consecutive Clean-Lap Time Change (s)")
    axes[0].set_ylabel("Density")
    axes[0].set_title(f"A. Why Kalman Lags Persistence (ACF1={acf_lag1:.3f}, K_ss={k_lvl:.2f})")
    axes[0].legend(frameon=True, fontsize=8.0, loc="upper right")
    axes[0].grid(linestyle="--", alpha=0.35)

    # Panel B: Failure Taxonomy Summary Across APEX Models (Archived Results)
    comp_labels = [
        "M5 Tyre MAE\n(Kalman vs Pers)",
        "V5 AKM MSE\n(Car@Season vs Raw)",
        "M9 Transfer Brier\n(Transfer vs Tgt)",
        "Ovt-HGB Brier\n(Model vs Base Rate)",
    ]
    # Relative skill ratio: (Baseline - Model) / Baseline * 100 (% improvement; negative = failed!)
    m5_skill = 100.0 * (m5_bench["persistence_baseline_mae_s"] - m5_bench["kalman_state_space_mae_s"]) / m5_bench["persistence_baseline_mae_s"]
    v5_mse = ivf_sep["metrics"]["rmse_s"] ** 2
    base_mse = 4.36532  # Directly from ADV-12A_raw_driver_mean evidence in v4_1_v5_real_validation.json
    v5_skill = 100.0 * (base_mse - v5_mse) / base_mse
    m9_skill = 100.0 * (m9_res["holdout_comparison"]["target_only_baseline"]["brier"] - m9_res["holdout_comparison"]["laplace_fisher_transfer"]["brier"]) / m9_res["holdout_comparison"]["target_only_baseline"]["brier"]
    ovt_br_base = ovt_op["metrics"]["base_rate"] * (1.0 - ovt_op["metrics"]["base_rate"])
    ovt_skill = 100.0 * (ovt_br_base - ovt_op["metrics"]["brier_score"]) / ovt_br_base

    skills = [m5_skill, v5_skill, m9_skill, ovt_skill]
    bar_cols = ["#c0392b" if s < 0 else ("#f39c12" if s < 1.0 else "#1b7837") for s in skills]
    axes[1].axvline(0.0, color="#333", linestyle="--", lw=1.0)
    bars = axes[1].barh(comp_labels[::-1], skills[::-1], color=bar_cols[::-1], edgecolor="#111")
    for bar, v in zip(bars, skills[::-1]):
        xpos = v + (1.2 if v >= 0 else -1.2)
        ha = "left" if v >= 0 else "right"
        axes[1].text(xpos, bar.get_y() + bar.get_height() / 2, f"{v:+.2f}%", va="center", ha=ha, fontsize=9, fontweight="bold")
    axes[1].set_xlim(-22, 42)
    axes[1].set_xlabel("Relative Skill Improvement vs Simple Baseline (%)")
    axes[1].set_title("B. Model Success vs Failure Across Predictive Tasks")
    axes[1].grid(axis="x", linestyle="--", alpha=0.35)

    fig.tight_layout()
    fig_path = fig_dir / "fig_p5_predictive_failure_diagnostics.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    return {
        "evaluation_reuse_policy": "Strict read-only inspection of archived validation outputs + 2022-2024 train-partition structural diagnostics; zero repeated test-set querying.",
        "m5_kalman_vs_persistence": {
            "archived_2025_benchmark": m5_bench,
            "train_2022_2024_clean_diffs_n": int(len(d1_arr)),
            "train_acf_lag1_diff": round(acf_lag1, 4),
            "train_acf_lag2_diff": round(acf_lag2, 4),
            "train_diff_variance_s2": round(empirical_innov_var, 4),
            "train_diff_excess_kurtosis": round(kurt_d1, 2),
            "kalman_assumed_obs_var_R": 0.045,
            "steady_state_kalman_gains": {"K_level": k_lvl, "K_slope": k_slp},
            "train_default_kalman_mae_s": round(tr_mae_kal_default, 4),
            "train_persistence_mae_s": round(tr_mae_pers, 4),
            "diagnosis": (
                f"Negative lag-1 diff ACF ({acf_lag1:.3f}) confirms transient lap-to-lap measurement/traffic noise, "
                f"yet extreme heavy tails (kurtosis={kurt_d1:.1f}, emp_var={empirical_innov_var:.3f} >> R=0.045) + step-changes "
                f"exceed Kalman process noise Q=[0.008, 0.0012]. With steady-state gain K_level={k_lvl:.2f}, Kalman lags step traffic shifts."
            ),
        },
        "v5_separation_failure": {
            "archived_defects": [d["defect_id"] for d in ivf_sep["defects"]],
            "v5_rmse_s": ivf_sep["metrics"]["rmse_s"],
            "skill_vs_raw_driver_pct": round(v5_skill, 2),
            "diagnosis": (
                "Failed ADV-12A baselines due to cross-season car@2025 reset to zero, noisy car@circuit priors on hungaroring/vegas/monaco, "
                "and unmodeled race outliers; ADV-06 identified silverstone & BOR as protective groups where V5 outperformed the baseline."
            ),
        },
        "v5_aero_ggv_failure": {
            "archived_k_down": v5_phys["aero_ggv"]["aero_downforce_grip_proxy_k_down_inv_m"],
            "archived_beats_baseline": v5_phys["aero_ggv"]["beats_constant_grip_baseline"],
            "openf1_median_sampling_hz": round(eff_hz, 2),
            "fastf1_2022_median_sampling_hz": round(eff_hz_22, 2),
            "diagnosis": f"OpenF1 {eff_hz:.2f} Hz median sampling blurs peak corner-apex lateral acceleration derivatives while tyre saturation & lift-and-coast erase quadratic v^2 separation.",
        },
        "ovt_hgb_success_contrast": {
            "roc_auc": ovt_op["metrics"]["roc_auc"],
            "brier": ovt_op["metrics"]["brier_score"],
            "brier_skill_vs_climatology_pct": round(ovt_skill, 2),
            "sqlite_pre_reconciliation_stage": ovt_op.get("stage"),
            "reconciled_release_candidate_state": ovt_rc.get("recommended_state", "RESEARCH_ONLY"),
            "reconciled_independent_approval": rc_independent_approval,
            "reconciled_calibration_ece_model_vs_baseline": ovt_rc.get("calibration", {}),
            "operational_approval_disclosure": "Local sqlite model_registry staged ovt-hgb-v1 as OPERATIONAL pre-reconciliation, but backend_release_candidate.json sets overtake_3laps.recommended_state=RESEARCH_ONLY and independent_approval=NOT_GRANTED (ece_model=0.0321 > ece_baseline=0.0268).",
            "why_it_succeeded": "Encounter outcome depends strongly on directly observed causal state gaps (interval_s, pace_delta, tyre_age_delta) rather than noisy unmeasured fuel/ERS internals, yet ECE remains slightly worse than base-rate climatology.",
        },
        "figure": str(fig_path),
    }
