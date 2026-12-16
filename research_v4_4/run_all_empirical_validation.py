from __future__ import annotations

"""
Unified Empirical Scientific Validation Runner for APEX V4.4 Mathematical Foundation.

Executes all 7 packages strictly in dependency order:
  PKG-02 -> PKG-03 -> PKG-04 -> PKG-01 -> PKG-06 -> PKG-05 -> PKG-07

Strictly enforces:
- ReadOnlyDevSandbox (90 dev races 2022-01..2025-22; 25-race Codex holdout quarantined).
- Race-specific scheduled distances (`DB_RACES_TOTAL_LAPS`, zero 58-lap fallback).
- Readiness cap `RESEARCH_ONLY`.
Exports:
- `research_v4_4/results/v4_4_empirical_validation_results.json`
- Scientific figures in `research_v4_4/figures/`
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_REPO_ROOT / "research_v4_4") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "research_v4_4"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg03_tyre_deg import HierarchicalTyreModel
from research_v4_4.empirical_data import extract_clean_stint_laps, load_verified_dev_races
from research_v4_4.eval_pkg01_overtaking import run_pkg01_validation
from research_v4_4.eval_pkg02_corner_physics import run_pkg02_validation
from research_v4_4.eval_pkg03_tyre_deg import run_pkg03_validation
from research_v4_4.eval_pkg04_laptime_ssm import run_pkg04_validation
from research_v4_4.eval_pkg05_strategy import run_pkg05_validation
from research_v4_4.eval_pkg06_driver_car import run_pkg06_validation
from research_v4_4.eval_pkg07_race_sim import run_pkg07_validation

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
FIGURES_DIR = BASE_DIR / "figures"


def _fit_reconciled_pkg03_train(sandbox: ReadOnlyDevSandbox, races_df) -> HierarchicalTyreModel:
    clean = extract_clean_stint_laps(sandbox, races_df)
    clean = clean[clean.groupby("stint_key")["lap_number"].transform("count") >= 6].copy()
    tr = clean[clean["season"] <= 2024].copy()
    y_centered = 90.0 + (tr["lap_s"] - tr.groupby("stint_key")["lap_s"].transform("mean"))
    return HierarchicalTyreModel(team_lambda=12.0, huber_delta=0.4).fit(
        y_centered.to_numpy(float),
        tr["lap_number"].to_numpy(float),
        tr["tyre_life"].to_numpy(float),
        tr["compound"].to_numpy(str),
        tr["constructor_id"].fillna("unknown").to_numpy(str),
        tr["is_traffic_lt_1_5"].to_numpy(float),
        cluster_ids=tr["race_id"].to_numpy(str),
    )


def _generate_figures(res: Dict[str, Any]) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    pkgs = res["packages"]

    # Fig 1: PKG-03 & PKG-04 Chronological 2025 Error & Calibration Reconciliation
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=150)

    p3 = pkgs["PKG-03"]["chronological_2025_validation"]
    labels_3 = ["Raw V4.4\n(Uncentered)", "Flat Zero\nBaseline", "Stint-Centered\nPKG-03"]
    vals_3 = [
        p3["raw_uncentered_full_2025_trajectory"]["cumulative_stint_mae_s"],
        p3["reconciled_full_2025_r1_22_trajectory"]["flat_zero_deg_mae_s"],
        p3["reconciled_full_2025_r1_22_trajectory"]["cumulative_stint_mae_s"],
    ]
    colors_3 = ["#F22D40", "#8292A5", "#27B376"]
    axes[0].bar(labels_3, vals_3, color=colors_3, width=0.55)
    axes[0].set_ylabel("Cumulative Within-Stint MAE (s)")
    axes[0].set_title("PKG-03: Raw Track Confound vs Stint-Centered (2025, n=14,590)")
    for i, v in enumerate(vals_3):
        axes[0].text(i, v + 0.06, f"{v:.3f}s", ha="center", fontsize=9, fontweight="bold")

    p4 = pkgs["PKG-04"]["conditional_green_benchmarks"]
    labels_4 = ["V4.4 Raw\n(drift=0)", "V4.4 Fixed\n(Regime Reset)", "V4.1\nKalman", "1-Lap\nPersistence"]
    vals_4 = [
        p4["pkg04_ssm_drift0"]["mae_full_2025_s"],
        p4["pkg04_regime_reset"]["mae_full_2025_s"],
        p4["kalman_v41"]["mae_full_2025_s"],
        p4["persistence"]["mae_full_2025_s"],
    ]
    colors_4 = ["#F22D40", "#27B376", "#5A8DEE", "#8292A5"]
    axes[1].bar(labels_4, vals_4, color=colors_4, width=0.55)
    axes[1].set_ylabel("Conditional Green 1-Lap MAE (s)")
    axes[1].set_title("PKG-04: Student-t Lock-in Fix (2025, n=14,938)")
    for i, v in enumerate(vals_4):
        axes[1].text(i, v + 0.04, f"{v:.3f}s", ha="center", fontsize=9, fontweight="bold")

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_v4_4_01_tyre_and_laptime_ssm.png")
    plt.close(fig)

    # Fig 2: PKG-01 Leakage Audit & PKG-06 Bipartite Non-Identifiability
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=150)
    p1_tbl = pkgs["PKG-01"]["table_closing_rate_dev_val_full_2025"]
    p1_cau = pkgs["PKG-01"]["causal_entry_only_dev_val_full_2025"]
    cats_1 = ["Simple Logit\n(Table CR)", "PKG-01 H3\n(Table CR)", "Simple Logit\n(Causal CR)", "PKG-01 H3\n(Causal CR)"]
    aucs_1 = [
        p1_tbl["simple_3feat_logit"]["roc_auc"],
        p1_tbl["pkg01_dynamic_h3"]["roc_auc"],
        p1_cau["simple_3feat_logit"]["roc_auc"],
        p1_cau["pkg01_dynamic_h3"]["roc_auc"],
    ]
    axes[0].bar(cats_1, aucs_1, color=["#F22D40", "#E85D75", "#5A8DEE", "#27B376"], width=0.55)
    axes[0].set_ylim(0.5, 1.0)
    axes[0].set_ylabel("ROC-AUC (2025 Full Dev-Val)")
    axes[0].set_title("PKG-01: Post-Entry Table closing_rate Leakage vs Causal")
    for i, v in enumerate(aucs_1):
        axes[0].text(i, v + 0.01, f"{v:.3f}", ha="center", fontsize=9, fontweight="bold")

    p6_q = pkgs["PKG-06"]["qualifying_cohort"]["dev_val_full_2025_r1_22"]
    p6_r = pkgs["PKG-06"]["clean_race_pace_cohort"]["dev_val_full_2025_r1_22"]
    x = np.arange(3)
    q_vals = [p6_q["pkg06_driver_only_v44"]["rmse_pct"], p6_q["pkg06_canonical_team"]["rmse_pct"], p6_q["simple_driver_mean"]["rmse_pct"]]
    r_vals = [p6_r["pkg06_driver_only_v44"]["rmse_pct"], p6_r["pkg06_canonical_team"]["rmse_pct"], p6_r["simple_driver_mean"]["rmse_pct"]]
    axes[1].bar(x - 0.18, q_vals, width=0.35, label="Dry Qualifying", color="#5A8DEE")
    axes[1].bar(x + 0.18, r_vals, width=0.35, label="Dry Clean Race Pace", color="#27B376")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(["PKG-06 (team@yr\nunseen 2025)", "PKG-06\n(canonical team)", "Simple Driver\nMean"])
    axes[1].set_ylabel("Out-of-Sample RMSE (% off session median)")
    axes[1].set_title("PKG-06: Team@Season OOS Non-Identifiability (2025)")
    axes[1].legend()

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_v4_4_02_overtaking_leakage_and_driver_car.png")
    plt.close(fig)

    # Fig 3: PKG-07 Multi-Car Race Sim Brier Calibration
    fig, ax = plt.subplots(figsize=(7.5, 4.6), dpi=150)
    p7 = pkgs["PKG-07"]["full_2025_r1_22"]
    metrics_7 = ["Win Brier", "Podium Brier", "Top-10 Brier"]
    sim_b = [p7["win_brier"]["pkg07"], p7["podium_brier"]["pkg07"], p7["top10_brier"]["pkg07"]]
    base_b = [p7["win_brier"]["grid_base_rate"], p7["podium_brier"]["grid_base_rate"], p7["top10_brier"]["grid_base_rate"]]
    x7 = np.arange(3)
    ax.bar(x7 - 0.18, base_b, width=0.35, label="2022-24 Grid Base Rate", color="#8292A5")
    ax.bar(x7 + 0.18, sim_b, width=0.35, label="PKG-07 Simulate Race", color="#27B376")
    ax.set_xticks(x7)
    ax.set_xticklabels(metrics_7)
    ax.set_ylabel("Brier Score (Lower is Better)")
    ax.set_title("PKG-07: Coupled Race Simulator vs Grid Base Rates (2025 Dry Races)")
    ax.legend()
    for i, (bv, sv) in enumerate(zip(base_b, sim_b)):
        ax.text(i - 0.18, bv + 0.003, f"{bv:.4f}", ha="center", fontsize=8)
        ax.text(i + 0.18, sv + 0.003, f"{sv:.4f}", ha="center", fontsize=8)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_v4_4_03_pkg07_race_simulation_brier.png")
    plt.close(fig)


def run_all() -> Dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    sandbox = ReadOnlyDevSandbox()
    races_df = load_verified_dev_races(sandbox)

    # Strict dependency sequence: PKG-02 -> PKG-03 -> PKG-04 -> PKG-01 -> PKG-06 -> PKG-05 -> PKG-07
    pkg02 = run_pkg02_validation(sandbox, races_df)
    pkg03 = run_pkg03_validation(sandbox, races_df)
    tyre_model = _fit_reconciled_pkg03_train(sandbox, races_df)
    pkg04 = run_pkg04_validation(sandbox, races_df, tyre_model=tyre_model)
    pkg01 = run_pkg01_validation(sandbox, races_df)
    pkg06 = run_pkg06_validation(sandbox, races_df)
    pkg05 = run_pkg05_validation(sandbox, races_df)
    pkg07 = run_pkg07_validation(sandbox, races_df)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "governance": {
            "sandbox_isolation": "ReadOnlyDevSandbox (physically stripped 90 dev races 2022-01..2025-22)",
            "quarantined_holdout_races": len(sandbox.quarantined_races),
            "dev_races_audited": int(len(races_df)),
            "scheduled_distance_source": "DB_RACES_TOTAL_LAPS",
            "universal_58_lap_fallback_used": False,
            "max_model_readiness_status": "RESEARCH_ONLY",
        },
        "packages": {
            "PKG-02": pkg02,
            "PKG-03": pkg03,
            "PKG-04": pkg04,
            "PKG-01": pkg01,
            "PKG-06": pkg06,
            "PKG-05": pkg05,
            "PKG-07": pkg07,
        },
    }

    out_path = RESULTS_DIR / "v4_4_empirical_validation_results.json"
    out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    _generate_figures(payload)
    return payload


if __name__ == "__main__":
    res = run_all()
    print(f"Completed all 7 V4.4 packages. Output: {RESULTS_DIR / 'v4_4_empirical_validation_results.json'}")
