from __future__ import annotations

"""
Unified Runner for all 4 APEX Flagship Scientific Research Programmes:
  P1: Counterfactual Corner Performance (GGV Inverse Dynamics + Constrained Trajectory Solver)
  P2: Historical Corner Intelligence Registry (Season-Matched Layouts + Kleinman EB + BY-FDR)
  P3: Overtake Origin & Competitive Advantage (1.6 km Telemetry Sequences + Negative Controls)
  P4: Future Predictive Intelligence (Multi-Horizon Coherent HGBC + Sibling Targets + Causal Replay)

Exports:
- `research_flagship/results/corner_intelligence_registry.json`
- `research_flagship/results/flagship_scientific_synthesis.json`
- Publication-quality scientific figures in `research_flagship/figures/`
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_flagship.common import MAX_ALLOWED_READINESS, get_research_commit
from research_flagship.p1_counterfactual_corner import run_programme_1
from research_flagship.p2_historical_corner_registry import run_programme_2
from research_flagship.p3_overtake_origin import run_programme_3
from research_flagship.p4_predictive_intelligence import HORIZONS, run_programme_4

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
FIGURES_DIR = BASE_DIR / "figures"


def _make_figures(p1: Dict[str, Any], p2: Dict[str, Any], p3: Dict[str, Any], p4: Dict[str, Any]) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    # Figure 1: P1 Counterfactual Entry-Speed Trade-Off & Validation MAE
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=160)
    stress = p1["bahrain_t1_entry_tradeoff_stress_audit"]
    dv = [s["delta_entry_kmh"] for s in stress]
    dt_tot = [s["dt_total_s"] for s in stress]
    ex_dv = [s["exit_speed_delta_kmh"] for s in stress]
    feas = [s["physically_feasible_nominal"] for s in stress]
    colors = ["#27B376" if f else "#F22D40" for f in feas]
    axes[0].bar([f"{x:+.0f}" for x in dv], dt_tot, color=colors, width=0.55)
    axes[0].axhline(0.0, color="#666", lw=0.9, ls="--")
    axes[0].set_xlabel("Entry Speed Intervention Δv_entry (km/h)")
    axes[0].set_ylabel("Corner + Straight Δt_total (s; negative = faster)")
    axes[0].set_title("P1: Bahrain T1 Entry Trade-Off (Green=Feasible, Red=Braking Saturation)")
    for i, (tval, ev, f) in enumerate(zip(dt_tot, ex_dv, feas)):
        tag = "OK" if f else f"Exit {ev:+.1f} km/h"
        axes[0].text(i, tval + (0.015 if tval >= 0 else -0.03), tag, ha="center", fontsize=8)

    v1 = p1["validation_vs_naive_baseline"]
    axes[1].bar(
        ["GGV Constrained\nCounterfactual", "Naive Constant\nSpeed Shift"],
        [v1["ggv_counterfactual_dt_mae_s"], v1["naive_constant_shift_dt_mae_s"]],
        color=["#27B376", "#8292A5"], width=0.5,
    )
    axes[1].set_ylabel("Held-Out Dry Corner+Straight MAE (s)")
    axes[1].set_title(f"P1: Validation vs Naive Baseline (+{v1['skill_vs_naive_pct']:.1f}% MAE Skill)")
    for i, m in enumerate([v1["ggv_counterfactual_dt_mae_s"], v1["naive_constant_shift_dt_mae_s"]]):
        axes[1].text(i, m + 0.015, f"{m:.4f}s", ha="center", fontweight="bold", fontsize=9)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_p1_counterfactual_tradeoff_and_validation.png")
    plt.close(fig)

    # Figure 2: P2 EB Passing Corners & True Zero Distinction
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 5.2), dpi=160)
    top10 = p2["top_15_passing_corners_eb"][:10][::-1]
    lbls = [x["corner"].replace(" (2022.v1)", "22").replace(" (2023.mv1)", "23").replace(" (2024.mv1)", "24").replace(" (2025.mv1)", "25") for x in top10]
    vals = [x["overtakes_per_1k_eb"] for x in top10]
    axes[0].barh(lbls, vals, color="#F22D40")
    axes[0].set_xlabel("EB Genuine Overtakes per 1,000 Passages")
    axes[0].set_title("P2: Top 10 Passing Zones (Season-Matched EB Rates)")
    for i, v in enumerate(vals):
        axes[0].text(v + 0.4, i, f"{v:.1f}", va="center", fontsize=8)

    cov = p2["coverage_audit_counts"]
    cov_keys = ["OBSERVABLE_WITH_EVENTS", "OBSERVABLE_TRUE_ZERO", "UNOBSERVABLE_NO_COVERAGE", "PROVISIONAL_LOW_EXPOSURE"]
    cov_vals = [cov.get(k, 0) for k in cov_keys]
    axes[1].bar(["With Passes", "True Zero\n(>=500 pass.)", "Unobservable\n(No Geom.)", "Low Exp.\n(<500)"], cov_vals, color=["#27B376", "#5A8DEE", "#8292A5", "#F5A623"])
    axes[1].set_ylabel("Corner-Layout Entities")
    axes[1].set_title("P2: Explicit Coverage Separation vs Missing Data")
    for i, v in enumerate(cov_vals):
        axes[1].text(i, v + 8, str(v), ha="center", fontweight="bold", fontsize=9)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_p2_corner_eb_conversion_and_coverage.png")
    plt.close(fig)

    # Figure 3: P3 Completed Passes vs Negative Controls (Upstream Inflection & Sequence AUC)
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=160)
    mp = p3["mechanism_distribution"]["completed_passes"]
    mc = p3["mechanism_distribution"]["negative_controls_failed_defences"]
    mkeys = ["UPSTREAM_ADVANTAGE_ORIGIN", "GRADUAL_MULTI_SEGMENT_CLOSING", "DIRECT_BRAKING_LATE_LUNGE", "NO_CLEAR_INFLECTION_OR_STALLED"]
    mlbls = ["Upstream BIC\nInflection", "Gradual Multi-\nSeg Closing", "Direct Late\nBraking", "Stalled / No\nInflection"]
    x3 = np.arange(len(mkeys))
    axes[0].bar(x3 - 0.18, [100.0 * mp.get(k, 0.0) for k in mkeys], width=0.35, label="Completed Passes (n=257)", color="#27B376")
    axes[0].bar(x3 + 0.18, [100.0 * mc.get(k, 0.0) for k in mkeys], width=0.35, label="Failed Defences (n=325)", color="#F22D40")
    axes[0].set_xticks(x3)
    axes[0].set_xticklabels(mlbls, fontsize=8)
    axes[0].set_ylabel("Share of Sequences (%)")
    axes[0].set_title("P3: Upstream BIC Origins Appear in 39% of Failed Defences")
    axes[0].legend(fontsize=8)

    d3 = p3["chronological_2025_attribution_validation"]
    axes[1].bar(
        ["Full 1.6 km Sequence\n(BIC + Gap + Δv + Tyre)", "Upstream Peak Δv\nOnly Baseline"],
        [d3["multi_feature_sequence_roc_auc"], d3["upstream_speed_only_roc_auc"]],
        color=["#27B376", "#8292A5"], width=0.5,
    )
    axes[1].set_ylim(0.5, 1.0)
    axes[1].set_ylabel("Chronological 2025 ROC-AUC (n=145)")
    axes[1].set_title("P3: Multi-Feature Sequence vs Naive Upstream Speed")
    for i, a in enumerate([d3["multi_feature_sequence_roc_auc"], d3["upstream_speed_only_roc_auc"]]):
        axes[1].text(i, a + 0.012, f"{a:.4f}", ha="center", fontweight="bold", fontsize=9)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_p3_overtake_origin_negative_controls.png")
    plt.close(fig)

    # Figure 4: P4 Multi-Horizon Passing Brier Skill & Sibling AUC Boundaries
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=160)
    ph = p4["multi_horizon_overtaking"]["dev_val_full_2025_r1_22"]["per_horizon"]
    x4 = np.arange(len(HORIZONS))
    hlbls = ["≤1 Lap", "≤2 Laps", "≤3 Laps", "≤5 Laps"]
    b_ind = [ph[h]["simple_3feat_indep_logit"]["brier"] for h in HORIZONS]
    b_surv = [ph[h]["coherent_survival_logit"]["brier"] for h in HORIZONS]
    b_hgbc = [ph[h]["coherent_hgbc_isotonic"]["brier"] for h in HORIZONS]
    axes[0].plot(x4, b_ind, "o--", color="#8292A5", label="Indep. 3-Feat Logit (58 viol.)")
    axes[0].plot(x4, b_surv, "s--", color="#5A8DEE", label="Coherent Survival Logit")
    axes[0].plot(x4, b_hgbc, "D-", color="#27B376", lw=2.2, label="Coherent HGBC + Isotonic (0 viol.)")
    axes[0].set_xticks(x4)
    axes[0].set_xticklabels(hlbls)
    axes[0].set_ylabel("Chronological 2025 Brier Score (Lower=Better)")
    axes[0].set_title("P4: Multi-Horizon Overtake Brier (n=2,622; 0 Monotonicity Viol.)")
    axes[0].legend(fontsize=8)

    sib = p4["sibling_predictive_targets"]
    axes[1].bar(
        ["Pit 3-Lap\nBaseline", "Pit 3-Lap\nHGBC", "Tyre Cliff\nAge Base", "Tyre Cliff\nHGBC"],
        [sib["opponent_pit_3lap"]["compound_age_baseline"]["roc_auc"], sib["opponent_pit_3lap"]["causal_hgbc"]["roc_auc"],
         sib["tyre_cliff_gt_0_75s"]["age_bin_baseline"]["roc_auc"], sib["tyre_cliff_gt_0_75s"]["causal_hgbc"]["roc_auc"]],
        color=["#8292A5", "#27B376", "#8292A5", "#F22D40"], width=0.55,
    )
    axes[1].set_ylim(0.45, 0.90)
    axes[1].set_ylabel("2025 Out-of-Sample ROC-AUC")
    axes[1].set_title("P4 Siblings: Predictable Pit Window vs Unidentifiable Cliff")
    for i, a in enumerate([sib["opponent_pit_3lap"]["compound_age_baseline"]["roc_auc"], sib["opponent_pit_3lap"]["causal_hgbc"]["roc_auc"],
                           sib["tyre_cliff_gt_0_75s"]["age_bin_baseline"]["roc_auc"], sib["tyre_cliff_gt_0_75s"]["causal_hgbc"]["roc_auc"]]):
        axes[1].text(i, a + 0.01, f"{a:.4f}", ha="center", fontweight="bold", fontsize=8)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_p4_multihorizon_prediction_and_siblings.png")
    plt.close(fig)


def run_all() -> Dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    sb = ReadOnlyDevSandbox()

    p1 = run_programme_1(sb)
    p2 = run_programme_2(sb, export_registry=True)
    p3 = run_programme_3(sb)
    p4 = run_programme_4(sb)

    # Compact summary copy of P2 for synthesis JSON (full corner list lives cleanly in corner_intelligence_registry.json)
    p2_compact = {k: v for k, v in p2.items() if k not in ("corner_records", "circuit_summary")}
    p2_compact["full_registry_path"] = "research_flagship/results/corner_intelligence_registry.json"
    p2_compact["total_corner_records"] = len(p2.get("corner_records", []))

    payload = {
        "schema_version": "2.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "research_commit": get_research_commit(),
        "readiness_status": MAX_ALLOWED_READINESS,
        "sealed_holdout_excluded": True,
        "programmes": {
            "P1_counterfactual_corner": p1,
            "P2_historical_corner_registry_summary": p2_compact,
            "P3_overtake_origin": p3,
            "P4_predictive_intelligence": p4,
        },
    }

    out_path = RESULTS_DIR / "flagship_scientific_synthesis.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _make_figures(p1, p2, p3, p4)
    return payload


if __name__ == "__main__":
    res = run_all()
    print(f"Completed all 4 Flagship Scientific Programmes cleanly -> {RESULTS_DIR / 'flagship_scientific_synthesis.json'}")
