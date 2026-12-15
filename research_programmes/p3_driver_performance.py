from __future__ import annotations

"""
Programme 3 — Driver vs Constructor Performance Separation & Identifiability Limits.

Forensically diagnoses why V5's AKM Empirical-Bayes DriverConstructorSeparationModel
failed cross-season 2025 validation (RMSE = 2.1661s, failing ADV-12A baselines while
ADV-06 identified silverstone & BOR as top skill contributors whose removal worsens
the score), quantifies variance components (Constructor-Season vs Race vs Driver),
measures canonical lineage fragmentation (red_bull vs red_bull_racing, alfa/alfa_romeo/sauber,
alphatauri/rb, haas/haas_f1_team), and establishes strictly point-identified same-race
within-team teammate contrasts with Student-t CIs and BY-FDR multiplicity control.
"""

import math
from pathlib import Path
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd
from scipy import stats

from apex.science_v5.driver_constructor_separation import DriverConstructorSeparationModel
from research_programmes.data_sandbox import ReadOnlyDevSandbox

CANONICAL_TEAM_MAP = {
    "alfa_romeo": "sauber_lineage",
    "alfa": "sauber_lineage",
    "sauber": "sauber_lineage",
    "alphatauri": "rb_lineage",
    "rb": "rb_lineage",
    "red_bull": "red_bull_lineage",
    "red_bull_racing": "red_bull_lineage",
    "haas": "haas_lineage",
    "haas_f1_team": "haas_lineage",
}


def _build_dev_panel(sandbox: ReadOnlyDevSandbox) -> pd.DataFrame:
    laps = sandbox.dev_laps(clean_green_only=True)
    res = sandbox.dev_results("R")
    races = sandbox.dev_races()
    wx = sandbox.dev_weather()

    rmap = {(int(r.season), int(r.round_number)): str(r.circuit_id) for r in races.itertuples()}
    wmap = (
        wx.groupby(["season", "round_number"])["rainfall"]
        .max()
        .gt(0)
        .to_dict()
    )
    cmap = {(int(r.season), int(r.round_number), str(r.driver_code)): str(r.constructor_id) for r in res.itertuples()}

    df = laps.dropna(subset=["lap_time_ms"]).copy()
    df["race_id"] = df.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    df["circuit_id"] = [rmap.get((int(r.season), int(r.round_number)), "unknown") for r in df.itertuples()]
    df["is_wet_race"] = [bool(wmap.get((int(r.season), int(r.round_number)), False)) for r in df.itertuples()]
    df["constructor_id"] = [
        cmap.get((int(r.season), int(r.round_number), str(r.driver_code)), str(r.constructor_id or "unknown"))
        for r in df.itertuples()
    ]
    df["lap_s"] = df["lap_time_ms"] / 1000.0
    race_med = df.groupby("race_id")["lap_s"].transform("median")
    df["pace_residual_s"] = df["lap_s"] - race_med

    grp = (
        df.groupby(["race_id", "season", "round_number", "circuit_id", "constructor_id", "driver_code", "is_wet_race"], as_index=False)
        .agg(
            pace_residual_s=("pace_residual_s", "median"),
            pace_iqr_s=("pace_residual_s", lambda s: float(np.percentile(s, 75) - np.percentile(s, 25))),
            tyre_age=("tyre_life", "mean"),
            clean_laps=("lap_number", "count"),
        )
        .rename(columns={"driver_code": "driver_id"})
    )
    grp["canonical_team"] = grp["constructor_id"].map(lambda c: CANONICAL_TEAM_MAP.get(str(c), str(c)))
    return grp.sort_values(["season", "round_number", "driver_id"]).reset_index(drop=True)


def run_programme_3(sandbox: ReadOnlyDevSandbox, fig_dir: Path) -> Dict[str, Any]:
    panel = _build_dev_panel(sandbox)
    train = panel[panel["season"] <= 2024].copy()
    test = panel[panel["season"] == 2025].copy()

    # 1. Reproduce V5 AKM Failure & Decompose Squared Error Contributions
    mdl = DriverConstructorSeparationModel()
    mdl.fit(train)
    pred_v5 = (mdl._build_design(test) @ mdl._w).astype(float)
    raw_drv_map = train.groupby("driver_id")["pace_residual_s"].mean().to_dict()
    base_raw_drv = np.array([raw_drv_map.get(d, mdl._global_mean) for d in test["driver_id"]], dtype=float)
    err_v5_sq = (test["pace_residual_s"].to_numpy(float) - pred_v5) ** 2
    err_base_sq = (test["pace_residual_s"].to_numpy(float) - base_raw_drv) ** 2
    test = test.copy()
    test["pred_v5"] = pred_v5
    test["base_raw_drv"] = base_raw_drv
    test["err_v5_sq"] = err_v5_sq
    test["excess_sq_loss_vs_base"] = err_v5_sq - err_base_sq

    # Breakdown by unseen 2025 constructors, Silverstone wet madness, rookie BOR
    by_circuit = (
        test.groupby("circuit_id", as_index=False)
        .agg(
            n=("driver_id", "count"),
            rmse_v5=("err_v5_sq", lambda s: float(np.sqrt(np.mean(s)))),
            rmse_base=("excess_sq_loss_vs_base", lambda s: 0.0),  # filled below
            excess_mse=("excess_sq_loss_vs_base", "mean"),
            wet=("is_wet_race", "max"),
        )
        .sort_values("excess_mse", ascending=False)
    )
    # Recompute exact rmse_base per circuit cleanly
    rmse_base_c = test.groupby("circuit_id").apply(
        lambda g: float(np.sqrt(np.mean((g["pace_residual_s"] - g["base_raw_drv"]) ** 2))), include_groups=False
    ).to_dict()
    by_circuit["rmse_base"] = by_circuit["circuit_id"].map(rmse_base_c)

    by_driver_excess = (
        test.groupby("driver_id", as_index=False)
        .agg(
            n=("race_id", "count"),
            rmse_v5=("err_v5_sq", lambda s: float(np.sqrt(np.mean(s)))),
            excess_mse=("excess_sq_loss_vs_base", "mean"),
        )
        .sort_values("excess_mse", ascending=False)
    )

    # 2. Constructor String Fragmentation & Graph Diagnostics
    unseen_team_seasons = int((~test["constructor_id"].isin(train["constructor_id"])).sum())
    # Compare connected components before vs after unifying team lineages across seasons
    def _graph_stats(df_g: pd.DataFrame, team_col: str) -> Dict[str, Any]:
        G = nx.Graph()
        for r in df_g[["driver_id", team_col, "season"]].drop_duplicates().itertuples():
            G.add_edge(f"D::{r.driver_id}", f"C::{getattr(r, team_col)}@{int(r.season)}")
        comps = list(nx.connected_components(G))
        # Also test ignoring @season (team lineage graph across 2022-2025)
        G_lineage = nx.Graph()
        for r in df_g[["driver_id", team_col]].drop_duplicates().itertuples():
            G_lineage.add_edge(f"D::{r.driver_id}", f"T::{getattr(r, team_col)}")
        return {
            "car_season_components": len(comps),
            "team_lineage_components": len(list(nx.connected_components(G_lineage))),
        }

    g_raw = _graph_stats(panel, "constructor_id")
    g_canon = _graph_stats(panel, "canonical_team")

    # 3. Ablation: What actually fixes cross-season out-of-sample RMSE?
    # Test: (a) baseline raw driver, (b) V5 raw train->test, (c) V5 with canonical team names,
    # (d) Excluding verified wet/outlier race 2025-12 silverstone vs dry races only,
    # (e) Persistent car-lineage (without @season drop to zero in 2025)!
    dry_test = test[~test["is_wet_race"]].copy()
    rmse_v5_dry = float(np.sqrt(np.mean((dry_test["pace_residual_s"] - dry_test["pred_v5"]) ** 2)))
    rmse_base_dry = float(np.sqrt(np.mean((dry_test["pace_residual_s"] - dry_test["base_raw_drv"]) ** 2)))

    # Persistent canonical team prior (carrying 2024 canonical_team effect -> 2025 instead of resetting to 0!)
    train_2024_team = train[train["season"] == 2024].groupby("canonical_team")["pace_residual_s"].mean().to_dict()
    pred_persist_team = np.array([train_2024_team.get(ct, 0.0) for ct in test["canonical_team"]], dtype=float)
    rmse_persist_all = float(np.sqrt(np.mean((test["pace_residual_s"] - pred_persist_team) ** 2)))
    pred_persist_dry = np.array([train_2024_team.get(ct, 0.0) for ct in dry_test["canonical_team"]], dtype=float)
    rmse_persist_dry = float(np.sqrt(np.mean((dry_test["pace_residual_s"] - pred_persist_dry) ** 2)))

    # 4. Hierarchical Variance Decomposition (ETA-Squared on Dry Dev Panel 2022-2025 R22)
    dry_panel = panel[~panel["is_wet_race"]].copy()
    tot_ss = float(np.sum((dry_panel["pace_residual_s"] - dry_panel["pace_residual_s"].mean()) ** 2))
    cs_mean = dry_panel.groupby(["canonical_team", "season"])["pace_residual_s"].transform("mean")
    r_after_cs = dry_panel["pace_residual_s"] - cs_mean
    r2_car_season = 1.0 - float(np.sum(r_after_cs ** 2)) / max(1e-9, tot_ss)
    # Within car-season, how much incremental variance does driver explain?
    drv_within_mean = dry_panel.assign(r_cs=r_after_cs).groupby("driver_id")["r_cs"].transform("mean")
    r2_car_plus_driver = 1.0 - float(np.sum((r_after_cs - drv_within_mean) ** 2)) / max(1e-9, tot_ss)
    inc_r2_driver = r2_car_plus_driver - r2_car_season

    # 5. Strictly Point-Identified Same-Race Teammate Contrasts (Clean Race Pace + Qualifying!)
    # Use Q session_results where q1_ms/q2_ms/q3_ms exist + clean dry race pace
    q_res = sandbox.dev_results("Q")
    q_res = q_res.copy()
    q_res["best_q_ms"] = q_res[["q3_ms", "q2_ms", "q1_ms"]].min(axis=1)
    q_valid = q_res.dropna(subset=["best_q_ms", "constructor_id"]).copy()
    q_valid["canonical_team"] = q_valid["constructor_id"].map(lambda c: CANONICAL_TEAM_MAP.get(str(c), str(c)))
    q_valid["best_q_s"] = q_valid["best_q_ms"] / 1000.0

    teammate_pairs: List[Dict[str, Any]] = []
    for (team, s), grp in dry_panel.groupby(["canonical_team", "season"]):
        drvs = sorted(grp["driver_id"].unique())
        if len(drvs) < 2:
            continue
        # Compare top-2 most-started drivers in that canonical team-season
        top2 = grp["driver_id"].value_counts().index[:2].tolist()
        d1, d2 = sorted(top2)
        p1 = grp[grp["driver_id"] == d1].groupby("race_id")["pace_residual_s"].mean()
        p2 = grp[grp["driver_id"] == d2].groupby("race_id")["pace_residual_s"].mean()
        common = p1.index.intersection(p2.index)
        if len(common) < 6:
            continue
        diffs = (p1.loc[common] - p2.loc[common]).to_numpy(float)  # < 0 => d1 faster
        mean_d = float(np.mean(diffs))
        se_d = float(np.std(diffs, ddof=1) / math.sqrt(len(diffs)))
        t_crit = float(stats.t.ppf(0.975, df=max(1, len(diffs) - 1)))
        _, pval = stats.ttest_1samp(diffs, 0.0)
        # Qualifying gap on matched Q rounds
        qsub = q_valid[(q_valid["canonical_team"] == team) & (q_valid["season"] == s)]
        q1 = qsub[qsub["driver_code"] == d1].groupby("round_number")["best_q_s"].min()
        q2 = qsub[qsub["driver_code"] == d2].groupby("round_number")["best_q_s"].min()
        q_common = q1.index.intersection(q2.index)
        q_diff_s = float(np.mean((q1.loc[q_common] - q2.loc[q_common]).to_numpy(float))) if len(q_common) >= 5 else np.nan
        teammate_pairs.append(
            {
                "canonical_team": team,
                "season": int(s),
                "driver_a": d1,
                "driver_b": d2,
                "dry_shared_races": int(len(common)),
                "race_pace_delta_s": round(mean_d, 4),
                "se_s": round(se_d, 4),
                "ci95_s": [round(mean_d - t_crit * se_d, 4), round(mean_d + t_crit * se_d, 4)],
                "t_crit_95": round(t_crit, 3),
                "p_value": round(float(pval), 5),
                "quali_delta_s": round(q_diff_s, 4) if np.isfinite(q_diff_s) else None,
            }
        )

    tp_df = pd.DataFrame(teammate_pairs).sort_values("p_value")
    if not tp_df.empty:
        from research_programmes.p1_autonomous_discovery import _benjamini_yekutieli

        tp_df["by_fdr_q"] = np.round(_benjamini_yekutieli(tp_df["p_value"].to_numpy(float)), 5)

    # Generate Figure 3
    fig, axes = plt.subplots(1, 2, figsize=(13.8, 5.4), dpi=180)
    # Panel A: Variance Explained & Out-of-Sample RMSE Diagnostic
    labels_a = [
        "All 2025:\nV5 AKM\n(Full)",
        "All 2025:\nRaw Driver\nBaseline",
        "All 2025:\nCarry-2024\nTeam Prior",
        "Dry 2025:\nV5 AKM\n(No Wet)",
        "Dry 2025:\nCarry-2024\nTeam Prior",
    ]
    vals_a = [
        float(np.sqrt(np.mean(err_v5_sq))),
        float(np.sqrt(np.mean(err_base_sq))),
        rmse_persist_all,
        rmse_v5_dry,
        rmse_persist_dry,
    ]
    colors_a = ["#c0392b", "#7f8c8d", "#2980b9", "#d35400", "#1b7837"]
    b_a = axes[0].bar(labels_a, vals_a, color=colors_a, edgecolor="#111")
    for bar, v in zip(b_a, vals_a):
        axes[0].text(bar.get_x() + bar.get_width() / 2, v + 0.04, f"{v:.3f}s", ha="center", fontsize=8.5, fontweight="bold")
    axes[0].set_ylim(0, max(vals_a) * 1.18)
    axes[0].set_ylabel("Out-of-Sample 2025 Pace Residual RMSE (s/lap)")
    axes[0].set_title(f"A. Why V5 Failed 2025: Wet Outliers + Car@Season Reset\n(Car-Season Eta^2={r2_car_season:.2%}, Driver Incr={inc_r2_driver:.2%})")
    axes[0].grid(axis="y", linestyle="--", alpha=0.35)

    # Panel B: Point-Identified Same-Race Dry Teammate Contrasts (top 12 smallest p / largest shared races)
    tp_plot = tp_df[tp_df["dry_shared_races"] >= 10].head(12).copy()
    tp_plot["lbl"] = [f"{r.driver_a} vs {r.driver_b} ({r.season})" for r in tp_plot.itertuples()]
    axes[1].axvline(0.0, color="#555", linestyle="--", lw=1.0)
    axes[1].errorbar(
        tp_plot["race_pace_delta_s"].values[::-1],
        np.arange(len(tp_plot)),
        xerr=(tp_plot["t_crit_95"] * tp_plot["se_s"]).values[::-1],
        fmt="o",
        color="#1f4e78",
        ecolor="#1f4e78",
        capsize=3.5,
    )
    axes[1].set_yticks(np.arange(len(tp_plot)))
    axes[1].set_yticklabels(tp_plot["lbl"].values[::-1], fontsize=8.5)
    axes[1].set_xlabel("Matched Dry Race Pace Gap: Driver A - Driver B (s/lap, <0 => A faster)")
    axes[1].set_title("B. Point-Identified Same-Car Teammate Pace Contrasts")
    axes[1].grid(axis="x", linestyle="--", alpha=0.35)

    fig.tight_layout()
    fig_path = fig_dir / "fig_p3_driver_separability.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    return {
        "panel_rows": int(len(panel)),
        "train_2022_2024": int(len(train)),
        "test_2025_r01_r22": int(len(test)),
        "unseen_constructor_strings_in_2025_rows": unseen_team_seasons,
        "graph_diagnostics": {"raw_constructor_id": g_raw, "canonical_team_lineage": g_canon},
        "out_of_sample_2025_diagnosis": {
            "v5_akm_all_rmse_s": round(float(np.sqrt(np.mean(err_v5_sq))), 4),
            "raw_driver_baseline_all_rmse_s": round(float(np.sqrt(np.mean(err_base_sq))), 4),
            "carry_2024_canonical_team_all_rmse_s": round(rmse_persist_all, 4),
            "v5_akm_dry_only_rmse_s": round(rmse_v5_dry, 4),
            "raw_driver_dry_only_rmse_s": round(rmse_base_dry, 4),
            "carry_2024_canonical_team_dry_rmse_s": round(rmse_persist_dry, 4),
            "top_5_excess_loss_circuits": by_circuit.head(5).round(4).to_dict("records"),
            "top_5_excess_loss_drivers": by_driver_excess.head(5).round(4).to_dict("records"),
        },
        "dry_variance_decomposition": {
            "n_dry_driver_races": int(len(dry_panel)),
            "r2_car_season_only": round(r2_car_season, 4),
            "incremental_r2_driver_within_car": round(inc_r2_driver, 4),
            "residual_unexplained_share": round(1.0 - r2_car_plus_driver, 4),
        },
        "identified_teammate_contrasts": tp_df.to_dict("records"),
        "identifiability_limits_statement": (
            "Public lap/timing data cannot separately identify engine deployment vs aero efficiency, "
            "fuel-load trajectories, non-random driver-team matching, or unobserved team upgrades across seasons."
        ),
        "figure": str(fig_path),
    }
