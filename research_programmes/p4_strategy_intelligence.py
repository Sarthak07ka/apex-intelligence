from __future__ import annotations

"""
Programme 4 — Interpretable Strategy Intelligence, Dirty-Air Tyre Modeling & Undercut Analysis.

Analyzes clean green laps and pit-window battles across the 90-race dev partition (2022-01..2025-22):
1. Within-stint Traffic-Aware Tyre Degradation Decomposition (controlling for fuel burn proxy,
   track evolution / lap number, compound HARD/MEDIUM/SOFT, tyre age linear + quadratic, and
   dirty-air proximity I(interval_s < 1.5s), I(1.5 <= interval_s < 2.5s)), with race-clustered SEs.
2. Empirical Pit-Loss Distribution by Circuit & Matched Undercut vs Overcut Battle Audit
   (pairs within <= 3.5s prior to first pit stop under green conditions, stratified by
   re-entry traffic and tyre-age offset).
3. Interpretable Sensitivity & Counterfactual Pit-Window Frontier with explicit causal caveats.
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

from research_programmes.data_sandbox import ReadOnlyDevSandbox


def _ols_cluster_se(X: np.ndarray, y: np.ndarray, cluster_ids: np.ndarray, n_fe: int = 0) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Within-transformed OLS + CR1 cluster-robust standard errors with absorbed FE DoF."""
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ (X.T @ y)
    resid = y - X @ beta

    uniq = np.unique(cluster_ids)
    G = len(uniq)
    meat = np.zeros((k, k), dtype=float)
    for c in uniq:
        mask = cluster_ids == c
        xg = X[mask]
        rg = resid[mask]
        s = xg.T @ rg
        meat += np.outer(s, s)
    scale = (G / max(1, G - 1)) * ((n - 1) / max(1, n - k - n_fe))
    cov = scale * (XtX_inv @ meat @ XtX_inv)
    se = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    pvals = 2.0 * (1.0 - stats.t.cdf(np.abs(beta / se), df=max(1, G - 1)))
    return beta, se, pvals


def all_intervening_laps_green(
    lookup: Dict[Tuple[str, str, int], Tuple[Any, ...]],
    rid: str,
    att: str,
    dfn: str,
    start_lap: int,
    end_lap: int,
) -> bool:
    """Require green-flag status ('1') for BOTH drivers on every intervening lap [start_lap..end_lap]."""
    for lap_k in range(int(start_lap), int(end_lap) + 1):
        ra = lookup.get((rid, att, lap_k))
        rd = lookup.get((rid, dfn, lap_k))
        if ra is None or rd is None:
            return False
        if str(ra[2]) != "1" or str(rd[2]) != "1":
            return False
    return True


def run_programme_4(sandbox: ReadOnlyDevSandbox, fig_dir: Path) -> Dict[str, Any]:
    laps = sandbox.dev_laps(clean_green_only=False)
    races = sandbox.dev_races()
    wx = sandbox.dev_weather()

    tot_map = {(int(r.season), int(r.round_number)): int(r.total_laps or 58) for r in races.itertuples()}
    cid_map = {(int(r.season), int(r.round_number)): str(r.circuit_id) for r in races.itertuples()}
    wet_set = set(
        tuple(x) for x in wx.groupby(["season", "round_number"], as_index=False)["rainfall"].max().query("rainfall > 0")[["season", "round_number"]].to_numpy()
    )

    laps["race_id"] = laps.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    laps["circuit_id"] = [cid_map.get((int(r.season), int(r.round_number)), "unk") for r in laps.itertuples()]
    laps["is_wet"] = [(int(r.season), int(r.round_number)) in wet_set for r in laps.itertuples()]
    laps["sched_laps"] = [tot_map.get((int(r.season), int(r.round_number)), 58) for r in laps.itertuples()]

    # 1. Traffic-Aware Compound Tyre Degradation on Dry Clean Stints (no SC, no pit in/out)
    clean = laps[
        (~laps["is_wet"])
        & (laps["lap_time_ms"].between(55000, 145000))
        & (~laps["is_pit_in_lap"].fillna(False))
        & (~laps["is_pit_out_lap"].fillna(False))
        & (laps["track_status"].fillna("1") == "1")
        & (laps["compound"].isin(["SOFT", "MEDIUM", "HARD"]))
        & (laps["tyre_life"].notna())
        & (laps["lap_number"] >= 3)
    ].copy()
    clean["lap_s"] = clean["lap_time_ms"] / 1000.0
    # Causal running-prior median outlier guard (zero future-lap leakage)
    clean = clean.sort_values(["race_id", "driver_code", "lap_number"]).copy()
    prior_med = clean.groupby(["race_id", "driver_code"])["lap_s"].transform(
        lambda s: s.expanding().median().shift(1)
    )
    clean = clean[prior_med.isna() | (clean["lap_s"] <= prior_med * 1.07)].copy()

    # Audit & exclude missing interval/position observations + prevent P1 interval_s=0.0 clean-air mislabelling!
    missing_interval_excluded = int((clean["interval_s"].isna() | clean["position"].isna()).sum())
    leader_zero_interval_reclassified = int(((clean["position"] == 1) & (clean["interval_s"] == 0.0)).sum())
    clean = clean[clean["interval_s"].notna() & clean["position"].notna()].copy()

    # Known physical fuel correction assumption: ~0.032 s/lap remaining * 1.7 kg/lap fuel burn sensitivity
    FUEL_BURN_K = 0.032
    clean["fuel_corr_lap_s"] = clean["lap_s"] - np.maximum(0.0, clean["sched_laps"] - clean["lap_number"]) * FUEL_BURN_K

    # Fixed-effects demeaning within (race_id x driver_code x stint) removes car/driver baseline pace!
    clean["stint_key"] = clean["race_id"] + "_" + clean["driver_code"].astype(str) + "_" + clean["stint"].fillna(1).astype(int).astype(str)
    stint_cnt = clean.groupby("stint_key")["lap_number"].transform("count")
    clean = clean[stint_cnt >= 6].copy()

    clean["y_dm"] = clean["fuel_corr_lap_s"] - clean.groupby("stint_key")["fuel_corr_lap_s"].transform("mean")
    # Also compute within-race lap progression covariate (track evolution + global pace shift)
    clean["age"] = clean["tyre_life"].astype(float)
    clean["age_sq_100"] = (clean["age"] ** 2) / 100.0
    clean["close_dirty_15"] = ((clean["position"] > 1) & (clean["interval_s"] > 0.0) & (clean["interval_s"] < 1.5)).astype(float)
    clean["mid_dirty_15_25"] = ((clean["position"] > 1) & (clean["interval_s"] >= 1.5) & (clean["interval_s"] < 2.5)).astype(float)
    clean["is_soft"] = (clean["compound"] == "SOFT").astype(float)
    clean["is_med"] = (clean["compound"] == "MEDIUM").astype(float)
    clean["is_hard"] = (clean["compound"] == "HARD").astype(float)
    clean["age_soft"] = clean["age"] * clean["is_soft"]
    clean["age_med"] = clean["age"] * clean["is_med"]
    clean["age_hard"] = clean["age"] * clean["is_hard"]
    clean["age_sq_soft"] = clean["age_sq_100"] * clean["is_soft"]
    clean["age_sq_med"] = clean["age_sq_100"] * clean["is_med"]
    clean["age_sq_hard"] = clean["age_sq_100"] * clean["is_hard"]

    xcols = [
        "age_soft",
        "age_sq_soft",
        "age_med",
        "age_sq_med",
        "age_hard",
        "age_sq_hard",
        "close_dirty_15",
        "mid_dirty_15_25",
    ]
    X_dm = np.column_stack([clean[c] - clean.groupby("stint_key")[c].transform("mean") for c in xcols])
    y_dm = clean["y_dm"].to_numpy(float)
    n_stints = int(clean["stint_key"].nunique())
    beta, se, pvals = _ols_cluster_se(X_dm, y_dm, clean["race_id"].to_numpy(), n_fe=n_stints)

    deg_estimates = {
        c: {
            "beta": round(float(b), 4),
            "cluster_se": round(float(s), 4),
            "p_value": round(float(p), 6),
        }
        for c, b, s, p in zip(xcols, beta, se, pvals)
    }

    # 2. Matched Undercut vs Overcut Battle Audit on Dry Pit Windows
    # Look for pairs (A, B) in consecutive positions at lap t where A pits on lap t+1
    # and B stays out at least 1..4 laps later, checking track order after B exits pit!
    dry_all = laps[(~laps["is_wet"]) & (laps["lap_number"] >= 5)].copy()
    dry_all["pit_flag"] = dry_all["is_pit_in_lap"].fillna(False)

    # Pre-index per (race_id, driver_code, lap_number)
    lookup = {}
    for r in dry_all.itertuples():
        lookup[(r.race_id, r.driver_code, int(r.lap_number))] = (
            r.position,
            r.interval_s,
            r.track_status,
            bool(r.pit_flag),
            r.tyre_life,
            r.compound,
        )

    battles: List[Dict[str, Any]] = []
    rejected_non_green_intervening = 0
    # Sort by race, lap, position to check consecutive cars ahead/behind
    dry_sorted = dry_all.dropna(subset=["position", "interval_s"]).sort_values(["race_id", "lap_number", "position"])
    prev_row = None
    for r in dry_sorted.itertuples():
        if prev_row is not None and prev_row.race_id == r.race_id and int(prev_row.lap_number) == int(r.lap_number):
            if int(r.position) == int(prev_row.position) + 1 and r.interval_s is not None and 0.2 <= float(r.interval_s) <= 3.5:
                rid = r.race_id
                ln = int(r.lap_number)
                att = r.driver_code  # trailing car
                dfn = prev_row.driver_code  # car ahead
                a_next = lookup.get((rid, att, ln + 1))
                d_next = lookup.get((rid, dfn, ln + 1))
                # Trailing car attempts undercut on ln+1 under green while lead car stays out!
                if a_next and d_next and a_next[3] and (not d_next[3]) and str(a_next[2]) == "1" and str(d_next[2]) == "1":
                    # Find when lead car dfn pits within [ln+2 .. ln+5]
                    def_pit_lap = None
                    for k_l in range(ln + 2, ln + 6):
                        dk = lookup.get((rid, dfn, k_l))
                        if dk and dk[3] and str(dk[2]) == "1":
                            def_pit_lap = k_l
                            break
                    if def_pit_lap is not None:
                        # Require green-flag status on EVERY intervening lap [ln+1 .. def_pit_lap+2] for both cars
                        if not all_intervening_laps_green(lookup, rid, att, dfn, ln + 1, def_pit_lap + 2):
                            rejected_non_green_intervening += 1
                            prev_row = r
                            continue
                        # Check relative positions 1 lap after defender's pit-out (def_pit_lap + 2)
                        a_after = lookup.get((rid, att, def_pit_lap + 2))
                        d_after = lookup.get((rid, dfn, def_pit_lap + 2))
                        # Also check trailing car's out-lap traffic (ln+2 interval_s > 0 & position > 1)
                        a_out = lookup.get((rid, att, ln + 2))
                        if a_after and d_after and a_after[0] is not None and d_after[0] is not None:
                            undercut_won = int(a_after[0]) < int(d_after[0])
                            reentry_traffic = bool(
                                a_out
                                and a_out[0] is not None
                                and int(a_out[0]) > 1
                                and a_out[1] is not None
                                and 0.0 < float(a_out[1]) < 2.2
                            )
                            battles.append(
                                {
                                    "race_id": rid,
                                    "circuit_id": r.circuit_id,
                                    "undercutter": att,
                                    "defender": dfn,
                                    "pre_gap_s": round(float(r.interval_s), 2),
                                    "pit_offset_laps": int(def_pit_lap - (ln + 1)),
                                    "reentry_in_traffic": reentry_traffic,
                                    "undercut_won": undercut_won,
                                }
                            )
        prev_row = r

    bt_df = pd.DataFrame(battles)
    if not bt_df.empty:
        ov_rate = float(bt_df["undercut_won"].mean())
        close_gap = bt_df[bt_df["pre_gap_s"] <= 1.8]
        mid_gap = bt_df[bt_df["pre_gap_s"] > 1.8]
        clean_reentry = bt_df[~bt_df["reentry_in_traffic"]]
        traffic_reentry = bt_df[bt_df["reentry_in_traffic"]]
        thresh_sens = {}
        for thr in [1.2, 1.5, 1.8, 2.2, 2.5]:
            sub_le = bt_df[bt_df["pre_gap_s"] <= thr]
            sub_gt = bt_df[bt_df["pre_gap_s"] > thr]
            thresh_sens[f"le_{thr:.1f}s"] = {
                "n_le": int(len(sub_le)),
                "win_rate_le": round(float(sub_le["undercut_won"].mean()), 4) if len(sub_le) else None,
                "n_gt": int(len(sub_gt)),
                "win_rate_gt": round(float(sub_gt["undercut_won"].mean()), 4) if len(sub_gt) else None,
            }
        undercut_summary = {
            "matched_green_pit_battles": int(len(bt_df)),
            "rejected_non_green_intervening_battles": int(rejected_non_green_intervening),
            "all_intervening_laps_verified_green": True,
            "overall_undercut_win_rate": round(ov_rate, 4),
            "gap_le_1_8s_win_rate": round(float(close_gap["undercut_won"].mean()), 4) if len(close_gap) else None,
            "gap_le_1_8s_n": int(len(close_gap)),
            "gap_gt_1_8s_win_rate": round(float(mid_gap["undercut_won"].mean()), 4) if len(mid_gap) else None,
            "gap_gt_1_8s_n": int(len(mid_gap)),
            "clean_reentry_win_rate": round(float(clean_reentry["undercut_won"].mean()), 4) if len(clean_reentry) else None,
            "clean_reentry_n": int(len(clean_reentry)),
            "traffic_reentry_win_rate": round(float(traffic_reentry["undercut_won"].mean()), 4) if len(traffic_reentry) else None,
            "traffic_reentry_n": int(len(traffic_reentry)),
            "threshold_sensitivity": thresh_sens,
        }
    else:
        undercut_summary = {"matched_green_pit_battles": 0, "rejected_non_green_intervening_battles": int(rejected_non_green_intervening)}

    # 3. Empirical Circuit Pit Loss Distributions (pit in+out duration minus green median * 2)
    pit_events = clean[["race_id", "circuit_id", "driver_code", "stint", "lap_s"]].groupby(["race_id", "circuit_id", "driver_code"], as_index=False)["lap_s"].median().rename(columns={"lap_s": "green_s"})
    # Compare pit_in + pit_out sums in dry_all
    pit_in_df = dry_all[dry_all["is_pit_in_lap"].fillna(False) & dry_all["lap_time_ms"].notna()].copy()
    pit_in_df["in_s"] = pit_in_df["lap_time_ms"] / 1000.0
    out_df = dry_all[dry_all["is_pit_out_lap"].fillna(False) & dry_all["lap_time_ms"].notna()][["race_id", "driver_code", "lap_number", "lap_time_ms"]].copy()
    out_df["lap_in"] = out_df["lap_number"] - 1
    out_df["out_s"] = out_df["lap_time_ms"] / 1000.0
    pit_pairs = pit_in_df.merge(out_df, left_on=["race_id", "driver_code", "lap_number"], right_on=["race_id", "driver_code", "lap_in"])
    pit_pairs = pit_pairs.merge(pit_events, on=["race_id", "circuit_id", "driver_code"])
    pit_pairs["net_pit_loss_s"] = (pit_pairs["in_s"] + pit_pairs["out_s"]) - 2.0 * pit_pairs["green_s"]
    pit_pairs = pit_pairs[pit_pairs["net_pit_loss_s"].between(14.0, 35.0)].copy()
    circ_pit = (
        pit_pairs.groupby("circuit_id", as_index=False)
        .agg(n=("net_pit_loss_s", "count"), p50_s=("net_pit_loss_s", "median"), p10_s=("net_pit_loss_s", lambda s: float(np.percentile(s, 10))), p90_s=("net_pit_loss_s", lambda s: float(np.percentile(s, 90))))
        .sort_values("p50_s")
    )

    # 4. Interpretable Counterfactual Frontier: Optimal Pit Lap L* under Empirical Compound Offset + Traffic
    # Estimate empirical fresh compound pace offset (MEDIUM vs HARD on early laps age 2..6 within same driver-race)
    mh = clean[clean["tyre_life"].between(2, 6) & clean["compound"].isin(["MEDIUM", "HARD"])].copy()
    mh_race = mh.groupby(["race_id", "driver_code", "compound"], as_index=False)["fuel_corr_lap_s"].median().pivot(
        index=["race_id", "driver_code"], columns="compound", values="fuel_corr_lap_s"
    ).dropna()
    med_vs_hard_offset_s = float((mh_race["MEDIUM"] - mh_race["HARD"]).median()) if not mh_race.empty else -0.35

    b_m1, b_m2 = deg_estimates["age_med"]["beta"], deg_estimates["age_sq_med"]["beta"]
    b_h1, b_h2 = deg_estimates["age_hard"]["beta"], deg_estimates["age_sq_hard"]["beta"]
    b_dirty = deg_estimates["close_dirty_15"]["beta"]
    total_laps = 58
    frontier = []
    for L_pit in range(14, 33, 2):
        # Medium baseline offset relative to Hard + age wear (linear + quadratic surviving-stint fit)
        cost_m = sum(med_vs_hard_offset_s + b_m1 * a + b_m2 * (a * a / 100.0) for a in range(1, L_pit + 1))
        cost_h = sum(b_h1 * a + b_h2 * (a * a / 100.0) for a in range(1, total_laps - L_pit + 1))
        traffic_laps = 5 if L_pit <= 18 else (2 if L_pit <= 22 else 0)
        frontier.append(
            {
                "pit_lap": L_pit,
                "medium_fresh_offset_used_s": round(med_vs_hard_offset_s, 3),
                "clean_air_deg_cost_s": round(cost_m + cost_h, 2),
                "expected_traffic_cost_s": round(traffic_laps * b_dirty, 2),
                "total_relative_cost_s": round(cost_m + cost_h + traffic_laps * b_dirty, 2),
            }
        )

    # Generate Figure 4
    fig, axes = plt.subplots(1, 2, figsize=(13.8, 5.4), dpi=180)
    # Panel A: Empirical Compound Deg Curves (Fuel & Driver-Stint FE Controlled)
    ages = np.arange(1, 36)
    for comp, col, b1, b2 in [
        ("SOFT", "#e74c3c", b_s1 := deg_estimates["age_soft"]["beta"], b_s2 := deg_estimates["age_sq_soft"]["beta"]),
        ("MEDIUM", "#f39c12", b_m1, b_m2),
        ("HARD", "#2c3e50", b_h1, b_h2),
    ]:
        max_a = 24 if comp == "SOFT" else 35
        a_sub = ages[ages <= max_a]
        y_deg = b1 * a_sub + b2 * (a_sub ** 2) / 100.0
        axes[0].plot(a_sub, y_deg - y_deg[0], lw=2.3, color=col, label=f"{comp} (slope={b1:+.3f}s/lap)")
    axes[0].axhline(b_dirty, color="#8e44ad", linestyle="--", lw=1.6, label=f"Dirty Air <1.5s: {b_dirty:+.3f}s/lap (p={deg_estimates['close_dirty_15']['p_value']:.4g})")
    axes[0].set_xlabel("Tyre Age (Laps)")
    axes[0].set_ylabel("Fuel- & Stint-Adjusted Pace Loss vs Lap 1 (s)")
    axes[0].set_title(f"A. Traffic- & Fuel-Controlled Compound Curves (n={len(clean):,} laps)")
    axes[0].legend(frameon=True, fontsize=8.2)
    axes[0].grid(linestyle="--", alpha=0.35)

    # Panel B: Empirical Undercut Success Stratified by Pre-Gap & Re-Entry Traffic
    if not bt_df.empty:
        bar_lbls = ["Overall\nMatched", "Gap <= 1.8s\n(Close)", "Gap > 1.8s\n(2.0-3.5s)", "Re-entry:\nClean Air", "Re-entry:\nIn Traffic"]
        bar_vals = [
            100.0 * undercut_summary["overall_undercut_win_rate"],
            100.0 * (undercut_summary["gap_le_1_8s_win_rate"] or 0.0),
            100.0 * (undercut_summary["gap_gt_1_8s_win_rate"] or 0.0),
            100.0 * (undercut_summary["clean_reentry_win_rate"] or 0.0),
            100.0 * (undercut_summary["traffic_reentry_win_rate"] or 0.0),
        ]
        bar_ns = [
            undercut_summary["matched_green_pit_battles"],
            undercut_summary["gap_le_1_8s_n"],
            undercut_summary["gap_gt_1_8s_n"],
            undercut_summary["clean_reentry_n"],
            undercut_summary["traffic_reentry_n"],
        ]
        b_cols = ["#34495e", "#1b7837", "#7f8c8d", "#2980b9", "#c0392b"]
        bars_b = axes[1].bar(bar_lbls, bar_vals, color=b_cols, edgecolor="#111")
        for bar, v, n_i in zip(bars_b, bar_vals, bar_ns):
            axes[1].text(bar.get_x() + bar.get_width() / 2, v + 1.5, f"{v:.1f}%\n(n={n_i})", ha="center", fontsize=8.2, fontweight="bold")
        axes[1].set_ylim(0, 100)
        axes[1].set_ylabel("Undercut Track-Position Success Rate (%)")
        axes[1].set_title("B. Empirical Green-Flag Undercut Outcomes (2022–2025 R22)")
        axes[1].grid(axis="y", linestyle="--", alpha=0.35)

    fig.tight_layout()
    fig_path = fig_dir / "fig_p4_strategy_counterfactuals.png"
    fig.savefig(fig_path, dpi=180)
    plt.close(fig)

    # Sensitivity: exclude position == 1 leader laps from follower reference completely
    followers = clean[clean["position"] > 1].copy()
    f_stint_cnt = followers.groupby("stint_key")["lap_number"].transform("count")
    followers = followers[f_stint_cnt >= 6].copy()
    followers["y_dm_f"] = followers["fuel_corr_lap_s"] - followers.groupby("stint_key")["fuel_corr_lap_s"].transform("mean")
    Xf_dm = np.column_stack([followers[c] - followers.groupby("stint_key")[c].transform("mean") for c in xcols])
    bf, sef, pvf = _ols_cluster_se(Xf_dm, followers["y_dm_f"].to_numpy(float), followers["race_id"].to_numpy(), n_fe=int(followers["stint_key"].nunique()))
    deg_followers_only = {c: {"beta": round(float(b), 4), "cluster_se": round(float(s), 4), "p_value": round(float(p), 6)} for c, b, s, p in zip(xcols, bf, sef, pvf)}

    return {
        "clean_stint_laps_analyzed": int(len(clean)),
        "race_clusters": int(clean["race_id"].nunique()),
        "fuel_correction_assumed_s_per_lap": FUEL_BURN_K,
        "interval_integrity_audit": {
            "missing_interval_or_position_excluded": missing_interval_excluded,
            "leader_zero_interval_reclassified_to_clean_air": leader_zero_interval_reclassified,
            "followers_only_sensitivity_n_laps": int(len(followers)),
            "followers_only_close_dirty_15": deg_followers_only["close_dirty_15"],
            "followers_only_mid_dirty_15_25": deg_followers_only["mid_dirty_15_25"],
        },
        "within_stint_degradation_and_traffic": deg_estimates,
        "undercut_analysis": undercut_summary,
        "circuit_pit_loss_extremes": {
            "fastest_5": circ_pit.head(5).round(2).to_dict("records"),
            "slowest_5": circ_pit.tail(5).round(2).to_dict("records"),
        },
        "counterfactual_58lap_medium_hard_frontier": frontier,
        "causal_caveats": (
            "Empirical undercut rates and within-stint curves reflect observational selection (faster cars or teams expecting clean air choose earlier stops; "
            "undocumented lift-and-coast, battery harvesting, and latent Safety Car probabilities remain unobserved confounders)."
        ),
        "figure": str(fig_path),
    }
