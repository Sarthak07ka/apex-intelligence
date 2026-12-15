from __future__ import annotations

"""
Programme 2 — Scientific Overtaking & Competitive Encounter Analysis.

Investigates all 10,632 competitive encounters and 3,360 genuine on-track overtakes
inside the strictly firewalled 90-race dev partition (2022-01..2025-22; sealed
25-race Codex holdout untouched so corpus-wide 13,737 / 4,499 remain quarantined):
1. Exposure-normalized encounter & conversion metrics per circuit-corner (per 1,000 passages).
2. Origin-to-completion sequential corner propagation distances & upstream leverage.
3. Multivariate logistic regression with CR1 race-clustered sandwich standard errors
   isolating entry gap, closing rate, tyre freshness, compound softness, car-pace delta,
   and circuit conversion difficulty.
4. Empirical-Bayes Beta-Binomial shrinkage ratings for Attacking Conversion and
   Disadvantaged-Defence Survival, paired with year-over-year (t vs t+1) persistence tests!
"""

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import optimize, stats

from research_programmes.data_sandbox import ReadOnlyDevSandbox

COMPOUND_SOFTNESS = {
    "SOFT": 3.0,
    "MEDIUM": 2.0,
    "HARD": 1.0,
    "INTERMEDIATE": 2.5,
    "WET": 2.5,
}


def _wilson_ci(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _fit_logit_cluster_se(X: np.ndarray, y: np.ndarray, cluster_ids: np.ndarray) -> Dict[str, Any]:
    """Fits L2-light logistic regression and computes exact CR1 cluster-robust sandwich SEs."""
    n, k = X.shape
    l2 = 1e-4

    def nll_grad(beta: np.ndarray) -> Tuple[float, np.ndarray]:
        z = np.clip(X @ beta, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-z))
        loss = -float(np.sum(y * np.log(p + 1e-12) + (1.0 - y) * np.log(1.0 - p + 1e-12))) + 0.5 * l2 * float(np.sum(beta[1:] ** 2))
        grad = X.T @ (p - y)
        grad[1:] += l2 * beta[1:]
        return loss, grad

    res = optimize.minimize(nll_grad, np.zeros(k), jac=True, method="BFGS")
    beta = res.x
    z = np.clip(X @ beta, -30.0, 30.0)
    p = 1.0 / (1.0 + np.exp(-z))
    w = p * (1.0 - p)
    H = (X * w[:, None]).T @ X + np.diag([0.0] + [l2] * (k - 1))
    H_inv = np.linalg.inv(H)

    # Cluster-robust meat matrix
    u = X * (y - p)[:, None]
    uniq_c = np.unique(cluster_ids)
    G = len(uniq_c)
    meat = np.zeros((k, k), dtype=float)
    for c in uniq_c:
        ug = u[cluster_ids == c].sum(axis=0)
        meat += np.outer(ug, ug)
    # Small-sample CR1 multiplier
    scale = (G / max(1, G - 1)) * ((n - 1) / max(1, n - k))
    cov_cr = scale * (H_inv @ meat @ H_inv)
    se_cr = np.sqrt(np.maximum(np.diag(cov_cr), 1e-12))
    z_stat = beta / se_cr
    p_vals = 2.0 * (1.0 - stats.norm.cdf(np.abs(z_stat)))
    return {
        "n_obs": int(n),
        "n_clusters": int(G),
        "beta": beta,
        "se_cr": se_cr,
        "z_stat": z_stat,
        "p_values": p_vals,
        "pseudo_r2": round(1.0 - float(np.sum(-(y * np.log(p + 1e-12) + (1.0 - y) * np.log(1.0 - p + 1e-12)))) / max(1e-9, float(-n * (y.mean() * math.log(y.mean() + 1e-12) + (1 - y.mean()) * math.log(1 - y.mean() + 1e-12)))), 4),
    }


def _empirical_bayes_beta_binomial(k_arr: np.ndarray, n_arr: np.ndarray) -> Tuple[float, float, np.ndarray]:
    """Method-of-moments Beta prior fit via Kleinman weighted sampling variance across entities."""
    valid = n_arr >= 10
    if valid.sum() < 5:
        p0 = float(k_arr.sum() / max(1, n_arr.sum()))
        return p0 * 20.0, (1.0 - p0) * 20.0, (k_arr + p0 * 20.0) / (n_arr + 20.0)
    rates = k_arr[valid] / n_arr[valid]
    wts = n_arr[valid].astype(float)
    mu = float(np.average(rates, weights=wts))
    var_obs = float(np.average((rates - mu) ** 2, weights=wts))
    # Weighted Kleinman expectation of binomial sampling variance
    sampling_var = float(np.average(mu * (1.0 - mu) / n_arr[valid], weights=wts))
    var_true = max(1e-4, var_obs - sampling_var)
    M = max(4.0, min(200.0, (mu * (1.0 - mu)) / var_true - 1.0))
    alpha0, beta0 = mu * M, (1.0 - mu) * M
    post_mean = (k_arr + alpha0) / (n_arr + alpha0 + beta0)
    return round(alpha0, 2), round(beta0, 2), post_mean


def _beta_credible_ci(k: int, n: int, alpha0: float, beta0: float) -> Tuple[float, float]:
    lo = float(stats.beta.ppf(0.025, k + alpha0, (n - k) + beta0))
    hi = float(stats.beta.ppf(0.975, k + alpha0, (n - k) + beta0))
    return (round(lo, 4), round(hi, 4))


def run_programme_2(sandbox: ReadOnlyDevSandbox, fig_dir: Path) -> Dict[str, Any]:
    enc = sandbox.dev_encounters()
    ovt = sandbox.dev_overtakes(genuine_only=True)
    cm = sandbox.dev_corner_metrics()
    laps = sandbox.dev_laps(clean_green_only=True)
    circuits = sandbox.dev_circuits()

    enc["race_id"] = enc.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)

    # 1. Estimate car-race median clean pace per (season, round_number, constructor_id) to control for machinery speed!
    car_pace = (
        laps.dropna(subset=["constructor_id", "lap_time_ms"])
        .groupby(["season", "round_number", "constructor_id"], as_index=False)["lap_time_ms"]
        .median()
        .assign(pace_s=lambda d: d["lap_time_ms"] / 1000.0)
    )
    pace_map = {(int(r.season), int(r.round_number), str(r.constructor_id)): float(r.pace_s) for r in car_pace.itertuples()}

    enc["att_pace_s"] = [pace_map.get((int(r.season), int(r.round_number), str(r.attacker_constructor)), np.nan) for r in enc.itertuples()]
    enc["def_pace_s"] = [pace_map.get((int(r.season), int(r.round_number), str(r.defender_constructor)), np.nan) for r in enc.itertuples()]
    # Positive means attacker's car is FASTER than defender's car (defender_pace - attacker_pace)
    enc["car_pace_advantage_s"] = enc["def_pace_s"] - enc["att_pace_s"]

    enc["att_soft"] = enc["attacker_compound"].astype(str).str.upper().map(COMPOUND_SOFTNESS)
    enc["def_soft"] = enc["defender_compound"].astype(str).str.upper().map(COMPOUND_SOFTNESS)
    enc["compound_softness_delta"] = enc["att_soft"] - enc["def_soft"]
    # Positive fresh_tyre_adv_laps: defender tyre age minus attacker tyre age (attacker fresher!)
    enc["attacker_fresher_laps"] = enc["defender_tyre_age"] - enc["attacker_tyre_age"]

    # Leave-one-race-out circuit conversion baseline
    circ_tot = enc.groupby("circuit_id")["converted"].agg(["sum", "count"])
    race_tot = enc.groupby(["circuit_id", "race_id"])["converted"].agg(["sum", "count"])
    loro_conv = []
    for r in enc.itertuples():
        cs, cn = circ_tot.loc[r.circuit_id, "sum"], circ_tot.loc[r.circuit_id, "count"]
        rs, rn = race_tot.loc[(r.circuit_id, r.race_id), "sum"], race_tot.loc[(r.circuit_id, r.race_id), "count"]
        loro_conv.append((cs - rs + 2.0) / max(1.0, (cn - rn + 10.0)))
    enc["circuit_loro_conv_rate"] = loro_conv

    # 2. Multivariate Regression on Complete Encounters (Clustered CR1 SEs across 90 races)
    reg_cols = [
        "entry_gap_s",
        "closing_rate_sps",
        "attacker_fresher_laps",
        "compound_softness_delta",
        "car_pace_advantage_s",
        "circuit_loro_conv_rate",
    ]
    reg_df = enc.dropna(subset=reg_cols + ["converted"]).copy()
    feat_labels = [
        "Intercept",
        "Entry Gap (s, per +0.5s)",
        "Closing Rate (s/s, per +0.1)",
        "Attacker Tyre Freshness (per +5 laps)",
        "Compound Softness Adv (+1 step)",
        "Car Pace Advantage (def-att, s/lap)",
        "Circuit LORO Conversion Rate (per +0.1)",
    ]
    X_raw = np.column_stack(
        [
            np.ones(len(reg_df)),
            reg_df["entry_gap_s"].to_numpy(float) / 0.5,
            reg_df["closing_rate_sps"].to_numpy(float) / 0.1,
            reg_df["attacker_fresher_laps"].to_numpy(float) / 5.0,
            reg_df["compound_softness_delta"].to_numpy(float),
            np.clip(reg_df["car_pace_advantage_s"].to_numpy(float), -4.0, 4.0),
            reg_df["circuit_loro_conv_rate"].to_numpy(float) / 0.1,
        ]
    )
    y_reg = reg_df["converted"].astype(int).to_numpy()
    fit_cr = _fit_logit_cluster_se(X_raw, y_reg, reg_df["race_id"].to_numpy())
    reg_table = []
    for name, b, se, z, pv in zip(feat_labels, fit_cr["beta"], fit_cr["se_cr"], fit_cr["z_stat"], fit_cr["p_values"]):
        reg_table.append(
            {
                "factor": name,
                "log_odds_beta": round(float(b), 4),
                "odds_ratio": round(float(math.exp(min(20.0, max(-20.0, b)))), 4),
                "cluster_se": round(float(se), 4),
                "z_stat": round(float(z), 2),
                "p_value": round(float(pv), 6),
            }
        )

    # 3. Sequential Origin -> Completion Corner Propagation & Exposure-Normalized Leverage
    n_corners_map = {cid: max(1, len(c.get("corners") or [])) for cid, c in circuits.items()}
    ovt_valid = ovt.dropna(subset=["origin_corner", "completion_corner"]).copy()
    deltas = []
    for r in ovt_valid.itertuples():
        nc = n_corners_map.get(str(r.circuit_id), 16)
        deltas.append((int(r.completion_corner) - int(r.origin_corner)) % nc)
    ovt_valid["corner_delta"] = deltas
    upstream_frac = float((ovt_valid["corner_delta"] > 0).mean()) if not ovt_valid.empty else 0.0
    lag_dist = ovt_valid["corner_delta"].value_counts().sort_index().head(8).to_dict()

    # Exposure-normalized corner table (per 1,000 car passages)
    cm_agg = (
        cm.groupby(["circuit_id", "corner_number"], as_index=False)
        .agg(
            passages=("passages_count", "sum"),
            encounters=("encounters_count", "sum"),
            genuine_passes=("genuine_overtakes_count", "sum"),
            origin_creations=("opportunity_creation_count", "sum"),
            failed_opps=("failed_opportunities_count", "sum"),
        )
    )
    cm_agg = cm_agg[cm_agg["passages"] >= 2000].copy()
    cm_agg["passes_per_1k"] = 1000.0 * cm_agg["genuine_passes"] / cm_agg["passages"]
    cm_agg["creations_per_1k"] = 1000.0 * cm_agg["origin_creations"] / cm_agg["passages"]
    cm_agg["enc_conversion_pct"] = 100.0 * cm_agg["genuine_passes"] / np.maximum(1, cm_agg["encounters"])
    top_conversion_corners = cm_agg.sort_values("passes_per_1k", ascending=False).head(10)[
        ["circuit_id", "corner_number", "passages", "passes_per_1k", "creations_per_1k", "enc_conversion_pct"]
    ].to_dict("records")
    top_origin_corners = cm_agg.sort_values("creations_per_1k", ascending=False).head(10)[
        ["circuit_id", "corner_number", "passages", "creations_per_1k", "passes_per_1k"]
    ].to_dict("records")

    # 4. Empirical-Bayes Attacking & Disadvantaged-Defence Ratings + Beta Credible Intervals
    att_g = enc.groupby("attacker").agg(k=("converted", "sum"), n=("converted", "count")).reset_index()
    att_g = att_g[att_g["n"] >= 30].copy()
    a_att, b_att, eb_att = _empirical_bayes_beta_binomial(att_g["k"].to_numpy(int), att_g["n"].to_numpy(int))
    att_g["raw_pct"] = 100.0 * att_g["k"] / att_g["n"]
    att_g["eb_pct"] = 100.0 * eb_att
    att_g["ci95_low_pct"] = [100.0 * _beta_credible_ci(int(r.k), int(r.n), a_att, b_att)[0] for r in att_g.itertuples()]
    att_g["ci95_high_pct"] = [100.0 * _beta_credible_ci(int(r.k), int(r.n), a_att, b_att)[1] for r in att_g.itertuples()]

    # Disadvantaged defense (both unconditional and competing-risk resolved non-pit subset)
    disadv = enc[(enc["attacker_fresher_laps"] >= 2) | (enc["car_pace_advantage_s"] >= 0.15)].copy()
    def_g = disadv.groupby("defender").agg(k=("defended", "sum"), n=("defended", "count")).reset_index()
    def_g = def_g[def_g["n"] >= 25].copy()
    a_def, b_def, eb_def = _empirical_bayes_beta_binomial(def_g["k"].to_numpy(int), def_g["n"].to_numpy(int))
    def_g["raw_pct"] = 100.0 * def_g["k"] / def_g["n"]
    def_g["eb_pct"] = 100.0 * eb_def
    def_g["ci95_low_pct"] = [100.0 * _beta_credible_ci(int(r.k), int(r.n), a_def, b_def)[0] for r in def_g.itertuples()]
    def_g["ci95_high_pct"] = [100.0 * _beta_credible_ci(int(r.k), int(r.n), a_def, b_def)[1] for r in def_g.itertuples()]

    # Competing-risk check: resolved encounters only (converted=1 or defended=1, excluding INTERRUPTED_PIT)
    enc_resolved = enc[enc["event_class"] != "INTERRUPTED_PIT"]
    pit_interrupted_n = int((enc["event_class"] == "INTERRUPTED_PIT").sum())

    # Year-over-Year Persistence Test (controlling for car pace residualization!)
    # Compute driver residual conversion after subtracting multivariate logistic expectation E[y | car_pace, tyres, gap, circuit]
    p_hat = 1.0 / (1.0 + np.exp(-np.clip(X_raw @ fit_cr["beta"], -30.0, 30.0)))
    reg_df["resid_att"] = y_reg - p_hat
    reg_df["resid_def"] = (1 - y_reg) - (1.0 - p_hat)

    def _yoy_persistence(col_drv: str, resid_col: str) -> Dict[str, Any]:
        drv_yr = reg_df.groupby([col_drv, "season"], as_index=False).agg(res=(resid_col, "mean"), n=(resid_col, "count"))
        drv_yr = drv_yr[drv_yr["n"] >= 15]
        pairs = []
        for s in [2022, 2023, 2024]:
            d1 = drv_yr[drv_yr["season"] == s].set_index(col_drv)["res"]
            d2 = drv_yr[drv_yr["season"] == s + 1].set_index(col_drv)["res"]
            common = d1.index.intersection(d2.index)
            for dr in common:
                pairs.append((float(d1.loc[dr]), float(d2.loc[dr])))
        if len(pairs) < 8:
            return {"n_pairs": len(pairs), "pearson_r": None, "p_value": None}
        x_a, y_b = zip(*pairs)
        r, p = stats.pearsonr(x_a, y_b)
        rho, sp = stats.spearmanr(x_a, y_b)
        return {
            "n_driver_year_pairs": len(pairs),
            "pearson_r": round(float(r), 4),
            "pearson_p": round(float(p), 4),
            "spearman_rho": round(float(rho), 4),
            "spearman_p": round(float(sp), 4),
            "repeatable_above_noise": bool(p < 0.05 and r > 0.15),
        }

    att_pers = _yoy_persistence("attacker", "resid_att")
    def_pers = _yoy_persistence("defender", "resid_def")

    # Circuit-level exposure summary
    circ_summ = (
        enc.groupby("circuit_id", as_index=False)
        .agg(encounters=("encounter_id", "count"), converted=("converted", "sum"))
        .assign(conv_pct=lambda d: 100.0 * d["converted"] / d["encounters"])
        .sort_values("conv_pct", ascending=False)
    )

    # Generate Figure 2
    fig, axes = plt.subplots(1, 2, figsize=(13.8, 5.4), dpi=180)
    # Panel A: Multivariate Odds Ratios with 95% Race-Clustered CI (excluding Intercept)
    sub_reg = reg_table[1:]
    names_a = [r["factor"] for r in sub_reg][::-1]
    betas = np.array([r["log_odds_beta"] for r in sub_reg][::-1])
    ses = np.array([r["cluster_se"] for r in sub_reg][::-1])
    y_pos = np.arange(len(names_a))
    axes[0].axvline(0.0, color="#666", linestyle="--", linewidth=1.0)
    axes[0].errorbar(betas, y_pos, xerr=1.96 * ses, fmt="o", color="#1f4e78", ecolor="#1f4e78", capsize=4, markersize=6, lw=1.6)
    axes[0].set_yticks(y_pos)
    axes[0].set_yticklabels(names_a, fontsize=8.5)
    axes[0].set_xlabel("Log-Odds Effect Size (95% CR1 Race-Clustered CI)")
    axes[0].set_title(f"A. Encounter Conversion Drivers (n={fit_cr['n_obs']:,}, {fit_cr['n_clusters']} races)")
    axes[0].grid(axis="x", linestyle="--", alpha=0.35)

    # Panel B: Empirical-Bayes Disadvantaged-Defence Survival (top 12 by exposure >=50)
    def_plot = def_g[def_g["n"] >= 50].sort_values("eb_pct", ascending=False).head(12)
    axes[1].errorbar(
        def_plot["eb_pct"].values[::-1],
        np.arange(len(def_plot)),
        xerr=[
            (def_plot["eb_pct"] - def_plot["ci95_low_pct"]).clip(lower=0.0).values[::-1],
            (def_plot["ci95_high_pct"] - def_plot["eb_pct"]).clip(lower=0.0).values[::-1],
        ],
        fmt="s",
        color="#8b1e3f",
        ecolor="#8b1e3f",
        capsize=3.5,
        label="EB Posterior Mean + 95% Beta Credible Interval",
    )
    axes[1].set_yticks(np.arange(len(def_plot)))
    axes[1].set_yticklabels([f"{r.defender} (n={int(r.n)})" for r in def_plot.iloc[::-1].itertuples()], fontsize=8.5)
    axes[1].set_xlabel("Disadvantaged-Defence Retention Rate (%)")
    axes[1].set_title(f"B. Disadvantaged Defence (YoY r={def_pers.get('pearson_r'):.3f}, p={def_pers.get('pearson_p'):.2f})", fontsize=10.5)
    axes[1].grid(axis="x", linestyle="--", alpha=0.35)

    fig.tight_layout()
    fig_path = fig_dir / "fig_p2_overtaking_science.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    return {
        "dev_encounters_total": int(len(enc)),
        "dev_converted_total": int(enc["converted"].sum()),
        "dev_defended_total": int(enc["defended"].sum()),
        "pit_interrupted_encounters": pit_interrupted_n,
        "resolved_only_defended_rate": round(float(enc_resolved["defended"].mean()), 4),
        "dev_conversion_rate": round(float(enc["converted"].mean()), 4),
        "dev_genuine_overtakes_total": int(len(ovt)),
        "corpus_reference_note": "Global registry reports 13,737 encounters & 4,499 genuine passes across 115 races; 3,105 encounters & 1,139 passes reside in the 25 quarantined races and remain strictly excluded.",
        "multivariate_cr1_logit": {
            "n_obs": fit_cr["n_obs"],
            "n_races_clustered": fit_cr["n_clusters"],
            "pseudo_r2": fit_cr["pseudo_r2"],
            "factors": reg_table,
        },
        "sequential_propagation": {
            "overtakes_with_both_corners": int(len(ovt_valid)),
            "upstream_origin_fraction": round(upstream_frac, 4),
            "corner_lag_distribution": {str(k): int(v) for k, v in lag_dist.items()},
        },
        "top_conversion_corners_per_1k_passages": top_conversion_corners,
        "top_origin_corners_per_1k_passages": top_origin_corners,
        "empirical_bayes_attackers": {
            "prior_alpha": a_att,
            "prior_beta": b_att,
            "top_10": att_g.sort_values("eb_pct", ascending=False).head(10).round(2).to_dict("records"),
            "yoy_residual_persistence": att_pers,
        },
        "empirical_bayes_disadvantaged_defenders": {
            "prior_alpha": a_def,
            "prior_beta": b_def,
            "top_10": def_g.sort_values("eb_pct", ascending=False).head(10).round(2).to_dict("records"),
            "yoy_residual_persistence": def_pers,
        },
        "circuit_conversion_extremes": {
            "highest_5": circ_summ.head(5).round(2).to_dict("records"),
            "lowest_5": circ_summ.tail(5).round(2).to_dict("records"),
        },
        "figure": str(fig_path),
    }
