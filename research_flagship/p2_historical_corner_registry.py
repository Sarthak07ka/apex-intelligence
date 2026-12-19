from __future__ import annotations

"""
Programme 2 — Season-Matched Historical Corner Intelligence Registry.

Builds a comprehensive, hierarchical multi-season registry of every Formula 1 corner
across the isolated 90-race dev corpus (2022-01..2025-22):
1. Season-matched circuit layout provenance (`circuits_registry`), separating changed layouts
   (e.g. Marina Bay 2022 23-turn vs 2023+ 19-turn) and marking geometry-absent venues (Shanghai)
   strictly as `UNOBSERVABLE_NO_COVERAGE` rather than encoding missingness as zero events.
2. Reconciles overlapping adjacent-corner extraction artefacts (e.g., acceleration kinks where
   legacy `entry_speed_p50 < min_speed_p50`) via corner-archetype tagging (`LOW`/`MEDIUM`/`HIGH` + braking).
3. Computes raw counts, passage-normalized rates (per 1,000 passages), encounter conversion,
   defensive survival, exposure-adjusted incident frequencies, and Kleinman Beta-Binomial
   Empirical Bayes posterior rates + 95% credible intervals stratified by corner speed class.
4. Evaluates multi-season contextual associations (speed drop, tyre age/compound deltas, wet vs dry)
   with Benjamini-Yekutieli FDR correction and chronological stability (`2022-23` vs `2024-25`).
5. Exports complete machine-readable `research_flagship/results/corner_intelligence_registry.json`.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from scipy import stats

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_flagship.common import (
    compute_corner_windows,
    load_dev_race_catalog,
    resolve_season_layout,
    wrap_research_artifact,
)

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _wilson_ci(k: int, n: int, z: float = 1.96) -> Tuple[Optional[float], Optional[float]]:
    if n <= 0:
        return (None, None)
    k = min(k, n)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(max(0.0, p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _kleinman_beta_binomial(k_arr: np.ndarray, n_arr: np.ndarray, min_n: int = 10) -> Tuple[float, float, np.ndarray]:
    valid = n_arr >= min_n
    if int(np.sum(valid)) < 4 or float(np.sum(n_arr)) == 0.0:
        p0 = float(np.sum(k_arr) / max(1, np.sum(n_arr))) if np.sum(n_arr) > 0 else 0.20
        a0, b0 = max(0.5, p0 * 15.0), max(0.5, (1.0 - p0) * 15.0)
        return round(a0, 3), round(b0, 3), (k_arr + a0) / (n_arr + a0 + b0)
    rates = np.clip(k_arr[valid] / n_arr[valid], 0.0, 1.0)
    wts = n_arr[valid].astype(float)
    mu = float(np.average(rates, weights=wts))
    var_obs = float(np.average((rates - mu) ** 2, weights=wts))
    samp_var = float(np.average(mu * (1.0 - mu) / n_arr[valid], weights=wts))
    var_true = max(1e-4, var_obs - samp_var)
    M = float(np.clip((mu * (1.0 - mu)) / var_true - 1.0, 4.0, 180.0))
    a0, b0 = max(0.25, mu * M), max(0.25, (1.0 - mu) * M)
    post = (k_arr + a0) / np.maximum(1.0, n_arr + a0 + b0)
    return round(a0, 3), round(b0, 3), post


def _benjamini_yekutieli(p_vals: List[float], alpha: float = 0.05) -> Tuple[List[float], List[bool]]:
    m = len(p_vals)
    if m == 0:
        return [], []
    c_m = sum(1.0 / i for i in range(1, m + 1))
    order = np.argsort(p_vals)
    raw = np.asarray(p_vals, dtype=float)
    adj_sorted = np.empty(m, dtype=float)
    running_min = 1.0
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        val = min(1.0, raw[idx] * m * c_m / rank)
        running_min = min(running_min, val)
        adj_sorted[rank - 1] = running_min
    adj = np.empty(m, dtype=float)
    adj[order] = adj_sorted
    return [round(float(x), 6) for x in adj], [bool(x <= alpha) for x in adj]


def _speed_class(min_kmh: Optional[float]) -> str:
    if min_kmh is None or not np.isfinite(min_kmh):
        return "UNKNOWN"
    if min_kmh < 115.0:
        return "LOW_SPEED"
    if min_kmh < 185.0:
        return "MEDIUM_SPEED"
    return "HIGH_SPEED"


def run_programme_2(sandbox: ReadOnlyDevSandbox, export_registry: bool = True) -> Dict[str, Any]:
    races_df, vers_by_circuit = load_dev_race_catalog(sandbox)
    cm = sandbox.dev_corner_metrics().copy()
    ov_all = sandbox.dev_overtakes(genuine_only=False).copy()
    ov_gen = ov_all[ov_all["is_genuine_on_track"] == True].copy()  # noqa: E712
    enc = sandbox.dev_encounters().copy()
    inc = sandbox.dev_incidents().copy()

    # Map every race corner observation strictly to its resolved (circuit_id, layout_version)
    race_lay_map = {
        (int(r.season), int(r.round_number)): (str(r.circuit_id), str(r.layout_version), str(r.layout_match_mode), bool(r.is_wet_race))
        for r in races_df.itertuples()
    }

    cm["layout_version"] = [race_lay_map[(int(s), int(r))][1] for s, r in zip(cm["season"], cm["round_number"])]
    cm["layout_match_mode"] = [race_lay_map[(int(s), int(r))][2] for s, r in zip(cm["season"], cm["round_number"])]

    ov_gen["layout_version"] = [race_lay_map.get((int(s), int(r)), ("", "unknown", "", False))[1] for s, r in zip(ov_gen["season"], ov_gen["round_number"])]
    enc["layout_version"] = [race_lay_map.get((int(s), int(r)), ("", "unknown", "", False))[1] for s, r in zip(enc["season"], enc["round_number"])]
    inc["layout_version"] = [race_lay_map.get((int(s), int(r)), ("", "unknown", "", False))[1] for s, r in zip(inc["season"], inc["round_number"])]

    # Audit overlapping-window artifact inside historical corner_metrics (entry_p50 < min_p50)
    valid_sp = cm["entry_speed_p50"].notna() & cm["min_speed_p50"].notna()
    window_artifact_n = int((cm.loc[valid_sp, "entry_speed_p50"] < cm.loc[valid_sp, "min_speed_p50"]).sum())

    # Aggregate over (circuit_id, layout_version, corner_number)
    agg = cm.groupby(["circuit_id", "layout_version", "corner_number"], as_index=False).agg(
        seasons_observed=("season", lambda x: sorted({int(v) for v in x})),
        races_observed=("round_number", "count"),
        passages_count=("passages_count", "sum"),
        encounters_count=("encounters_count", "sum"),
        overtake_candidates_count=("overtake_candidates_count", "sum"),
        genuine_overtakes_cm=("genuine_overtakes_count", "sum"),
        failed_opportunities_count=("failed_opportunities_count", "sum"),
        opportunity_creation_count=("opportunity_creation_count", "sum"),
        incidents_count=("incidents_count", "sum"),
        entry_speed_p50=("entry_speed_p50", "median"),
        min_speed_p50=("min_speed_p50", "median"),
        exit_speed_p50=("exit_speed_p50", "median"),
        braking_peak_g=("braking_peak_g", "median"),
    )

    # Also cross-check explicit completion counts directly from normalized overtakes table
    ov_counts = (
        ov_gen[ov_gen["completion_corner"].notna()]
        .assign(corner_number=lambda d: d["completion_corner"].astype(int))
        .groupby(["circuit_id", "layout_version", "corner_number"], as_index=False)
        .size()
        .rename(columns={"size": "overtakes_table_completions"})
    )
    orig_counts = (
        ov_gen[ov_gen["origin_corner"].notna()]
        .assign(corner_number=lambda d: d["origin_corner"].astype(int))
        .groupby(["circuit_id", "layout_version", "corner_number"], as_index=False)
        .size()
        .rename(columns={"size": "overtakes_table_origins"})
    )
    agg = agg.merge(ov_counts, on=["circuit_id", "layout_version", "corner_number"], how="left")
    agg = agg.merge(orig_counts, on=["circuit_id", "layout_version", "corner_number"], how="left")
    agg["overtakes_table_completions"] = agg["overtakes_table_completions"].fillna(0).astype(int)
    agg["overtakes_table_origins"] = agg["overtakes_table_origins"].fillna(0).astype(int)

    # Attach exact coordinates & non-overlapping Voronoi windows from circuits_registry
    coord_lookup: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    missing_geometry_venues = []
    for r in races_df.drop_duplicates(["circuit_id", "layout_version"]).itertuples():
        cid, lv = str(r.circuit_id), str(r.layout_version)
        lay = next((v for v in vers_by_circuit.get(cid, []) if str(v.get("layout_version")) == lv), None)
        if lay is None or not lay.get("corners"):
            missing_geometry_venues.append({"circuit_id": cid, "layout_version": lv, "reason": "NO_CORNER_GEOMETRY_JSON"})
            continue
        wins = compute_corner_windows(lay["corners"], float(lay.get("length_m") or 5500.0))
        for w in wins:
            coord_lookup[(cid, lv, w.corner_number)] = {
                "x_m": w.x_m,
                "y_m": w.y_m,
                "apex_distance_m": w.apex_m,
                "window_entry_m": w.s_entry_m,
                "window_exit_m": w.s_exit_m,
                "angle_deg": w.angle_deg,
                "track_length_m": float(lay.get("length_m") or 0.0),
            }

    # Build complete corner inventory including registered zero-metric / unobservable corners
    agg["speed_class"] = [_speed_class(v) for v in agg["min_speed_p50"]]

    # Empirical Bayes conversion rate priors STRATIFIED BY SPEED CLASS
    eb_priors_by_class: Dict[str, Tuple[float, float]] = {}
    agg["eb_conversion_rate"] = np.nan
    agg["eb_conversion_ci95_low"] = np.nan
    agg["eb_conversion_ci95_high"] = np.nan
    agg["eb_shrinkage_weight"] = np.nan

    for sc, idx in agg.groupby("speed_class").groups.items():
        sub = agg.loc[idx]
        # Bounded conversion numerator <= denominator for coherent Beta-Binomial model
        n_enc = sub["encounters_count"].to_numpy(int)
        k_ovt = np.minimum(n_enc, sub["genuine_overtakes_cm"].to_numpy(int))
        a0, b0, post = _kleinman_beta_binomial(k_ovt, n_enc, min_n=10)
        eb_priors_by_class[sc] = (a0, b0)
        agg.loc[idx, "eb_conversion_rate"] = np.round(post, 4)
        agg.loc[idx, "eb_shrinkage_weight"] = np.round(n_enc / np.maximum(1.0, n_enc + a0 + b0), 4)
        lo_vals, hi_vals = [], []
        for ki, ni in zip(k_ovt, n_enc):
            lo_vals.append(round(float(stats.beta.ppf(0.025, ki + a0, (ni - ki) + b0)), 4))
            hi_vals.append(round(float(stats.beta.ppf(0.975, ki + a0, (ni - ki) + b0)), 4))
        agg.loc[idx, "eb_conversion_ci95_low"] = lo_vals
        agg.loc[idx, "eb_conversion_ci95_high"] = hi_vals

    # Passage-level overtake and incident EB priors globally
    pass_arr = agg["passages_count"].to_numpy(int)
    ovt_pass_arr = np.minimum(pass_arr, agg["genuine_overtakes_cm"].to_numpy(int))
    inc_pass_arr = np.minimum(pass_arr, agg["incidents_count"].to_numpy(int))
    a_p, b_p, post_p = _kleinman_beta_binomial(ovt_pass_arr, pass_arr, min_n=300)
    a_i, b_i, post_i = _kleinman_beta_binomial(inc_pass_arr, pass_arr, min_n=300)

    registry_records: List[Dict[str, Any]] = []
    coverage_counts: Dict[str, int] = {}

    for pos_idx, row in enumerate(agg.itertuples()):
        p_cnt = int(row.passages_count)
        e_cnt = int(row.encounters_count)
        g_cnt = int(row.genuine_overtakes_cm)
        i_cnt = int(row.incidents_count)

        if p_cnt == 0:
            cov_status = "UNOBSERVABLE_NO_COVERAGE"
        elif p_cnt < 500:
            cov_status = "PROVISIONAL_LOW_EXPOSURE"
        elif g_cnt == 0:
            cov_status = "OBSERVABLE_TRUE_ZERO"
        else:
            cov_status = "OBSERVABLE_WITH_EVENTS"
        coverage_counts[cov_status] = coverage_counts.get(cov_status, 0) + 1

        geom_info = coord_lookup.get((row.circuit_id, row.layout_version, int(row.corner_number)), {})
        en_sp = float(row.entry_speed_p50) if pd.notna(row.entry_speed_p50) else None
        mi_sp = float(row.min_speed_p50) if pd.notna(row.min_speed_p50) else None
        ex_sp = float(row.exit_speed_p50) if pd.notna(row.exit_speed_p50) else None
        is_accel_kink = bool(en_sp is not None and mi_sp is not None and en_sp < mi_sp)
        raw_conv = round(g_cnt / e_cnt, 4) if e_cnt > 0 else None
        w_lo, w_hi = _wilson_ci(min(g_cnt, e_cnt), e_cnt)

        registry_records.append({
            "circuit_id": str(row.circuit_id),
            "layout_version": str(row.layout_version),
            "corner_number": int(row.corner_number),
            "seasons_observed": row.seasons_observed,
            "races_observed": int(row.races_observed),
            "coverage_status": cov_status,
            "geometry_and_window": geom_info if geom_info else None,
            "corner_profile": {
                "speed_class": row.speed_class,
                "likely_acceleration_kink_or_legacy_overlap": is_accel_kink,
                "entry_speed_p50_kmh": round(en_sp, 1) if en_sp is not None else None,
                "min_speed_p50_kmh": round(mi_sp, 1) if mi_sp is not None else None,
                "exit_speed_p50_kmh": round(ex_sp, 1) if ex_sp is not None else None,
                "speed_drop_kmh": round(en_sp - mi_sp, 1) if (en_sp is not None and mi_sp is not None) else None,
                "braking_peak_g": round(float(row.braking_peak_g), 3) if pd.notna(row.braking_peak_g) else None,
            },
            "raw_counts": {
                "passages_count": p_cnt,
                "encounters_count": e_cnt,
                "genuine_overtakes_count": g_cnt,
                "overtakes_table_completions": int(row.overtakes_table_completions),
                "overtakes_table_origins": int(row.overtakes_table_origins),
                "failed_opportunities_count": int(row.failed_opportunities_count),
                "incidents_count": i_cnt,
            },
            "exposure_normalized_rates": {
                "encounters_per_1k_passages": round(1000.0 * e_cnt / p_cnt, 3) if p_cnt > 0 else None,
                "overtakes_per_1k_passages_raw": round(1000.0 * g_cnt / p_cnt, 3) if p_cnt > 0 else None,
                "overtakes_per_1k_passages_eb": round(1000.0 * float(post_p[pos_idx]), 3),
                "raw_conversion_rate": raw_conv,
                "raw_conversion_wilson_95ci": [w_lo, w_hi],
                "eb_conversion_rate": float(row.eb_conversion_rate),
                "eb_conversion_95ci": [float(row.eb_conversion_ci95_low), float(row.eb_conversion_ci95_high)],
                "eb_shrinkage_weight": float(row.eb_shrinkage_weight),
                "defensive_survival_rate_eb": round(1.0 - float(row.eb_conversion_rate), 4),
                "incidents_per_1k_passages_raw": round(1000.0 * i_cnt / p_cnt, 3) if p_cnt > 0 else None,
                "incidents_per_1k_passages_eb": round(1000.0 * float(post_i[pos_idx]), 3),
            },
        })

    # Explicitly append registered geometry-missing circuit placeholders (e.g. Shanghai)
    for mg in missing_geometry_venues:
        has_any = any(x["circuit_id"] == mg["circuit_id"] and x["layout_version"] == mg["layout_version"] for x in registry_records)
        if not has_any:
            coverage_counts["UNOBSERVABLE_NO_COVERAGE"] = coverage_counts.get("UNOBSERVABLE_NO_COVERAGE", 0) + 1
            registry_records.append({
                "circuit_id": mg["circuit_id"],
                "layout_version": mg["layout_version"],
                "corner_number": None,
                "coverage_status": "UNOBSERVABLE_NO_COVERAGE",
                "abstention_reason": mg["reason"],
                "raw_counts": {"passages_count": 0, "encounters_count": 0, "genuine_overtakes_count": 0, "incidents_count": 0},
                "exposure_normalized_rates": {"raw_conversion_rate": None, "overtakes_per_1k_passages_raw": None},
            })

    # Contextual statistical hypotheses across corners & encounters with Benjamini-Yekutieli FDR
    hypotheses: List[Dict[str, Any]] = []
    # H1: Heavy braking speed-drop correlates with higher passes per 1,000 passages
    br_df = agg[(agg["passages_count"] >= 500) & agg["entry_speed_p50"].notna() & agg["min_speed_p50"].notna()].copy()
    br_df["drop"] = br_df["entry_speed_p50"] - br_df["min_speed_p50"]
    br_df["rate1k"] = 1000.0 * br_df["genuine_overtakes_cm"] / br_df["passages_count"]
    rho_br, p_br = stats.spearmanr(br_df["drop"], br_df["rate1k"])
    hypotheses.append({"id": "H1_braking_drop_vs_passes_per_1k", "n": int(len(br_df)), "effect_spearman_rho": round(float(rho_br), 4), "raw_p": float(p_br)})

    # H2: Low-speed corners (<115 km/h) vs High-speed corners (>=185 km/h) overtakes per 1k passages
    lo_rates = 1000.0 * br_df[br_df["speed_class"] == "LOW_SPEED"]["genuine_overtakes_cm"] / br_df[br_df["speed_class"] == "LOW_SPEED"]["passages_count"]
    hi_rates = 1000.0 * br_df[br_df["speed_class"] == "HIGH_SPEED"]["genuine_overtakes_cm"] / br_df[br_df["speed_class"] == "HIGH_SPEED"]["passages_count"]
    u_st, p_lh = stats.mannwhitneyu(lo_rates, hi_rates, alternative="greater")
    hypotheses.append({
        "id": "H2_low_speed_vs_high_speed_passes_per_1k",
        "n_low": int(len(lo_rates)), "n_high": int(len(hi_rates)),
        "median_low_per_1k": round(float(lo_rates.median()), 3), "median_high_per_1k": round(float(hi_rates.median()), 3),
        "raw_p": float(p_lh),
    })

    # H3: Chronological corner rank persistence (2022-2023 vs 2024-2025 passes/1k across same corners)
    c_early = cm[cm["season"] <= 2023].groupby(["circuit_id", "corner_number"], as_index=False).agg(p=("passages_count", "sum"), g=("genuine_overtakes_count", "sum"))
    c_late = cm[cm["season"] >= 2024].groupby(["circuit_id", "corner_number"], as_index=False).agg(p=("passages_count", "sum"), g=("genuine_overtakes_count", "sum"))
    m_st = c_early.merge(c_late, on=["circuit_id", "corner_number"], suffixes=("_e", "_l"))
    m_st = m_st[(m_st["p_e"] >= 300) & (m_st["p_l"] >= 300)]
    rho_st, p_st = stats.spearmanr(1000.0 * m_st["g_e"] / m_st["p_e"], 1000.0 * m_st["g_l"] / m_st["p_l"])
    hypotheses.append({"id": "H3_corner_yoy_temporal_stability_22_23_vs_24_25", "n_corners": int(len(m_st)), "effect_spearman_rho": round(float(rho_st), 4), "raw_p": float(p_st)})

    # H4: Attacker fresher tyre (tyre_age_delta = def - att >= 5 laps) raises encounter conversion rate (excluding pits/SC)
    enc_clean = enc[enc["event_class"].isin(["CONVERTED_PASS", "SUCCESSFUL_DEFENCE"]) & enc["tyre_age_delta"].notna()].copy()
    fresher = enc_clean[enc_clean["tyre_age_delta"] >= 5]["converted"].astype(int)
    older_eq = enc_clean[enc_clean["tyre_age_delta"] <= 0]["converted"].astype(int)
    _, p_tyre = stats.fisher_exact([[int(fresher.sum()), int(len(fresher) - fresher.sum())], [int(older_eq.sum()), int(len(older_eq) - older_eq.sum())]])
    hypotheses.append({
        "id": "H4_tyre_age_adv_ge_5_vs_le_0_conversion",
        "n_fresher": int(len(fresher)), "conv_fresher": round(float(fresher.mean()), 4),
        "n_older_or_eq": int(len(older_eq)), "conv_older_or_eq": round(float(older_eq.mean()), 4),
        "raw_p": float(p_tyre),
    })

    # H5: Wet vs Dry race conversion comparison
    enc_clean["is_wet"] = [race_lay_map.get((int(s), int(r)), ("", "", "", False))[3] for s, r in zip(enc_clean["season"], enc_clean["round_number"])]
    wet_c = enc_clean[enc_clean["is_wet"]]["converted"].astype(int)
    dry_c = enc_clean[~enc_clean["is_wet"]]["converted"].astype(int)
    _, p_wet = stats.fisher_exact([[int(wet_c.sum()), int(len(wet_c) - wet_c.sum())], [int(dry_c.sum()), int(len(dry_c) - dry_c.sum())]])
    hypotheses.append({
        "id": "H5_wet_vs_dry_encounter_conversion",
        "n_wet": int(len(wet_c)), "conv_wet": round(float(wet_c.mean()), 4) if len(wet_c) else None,
        "n_dry": int(len(dry_c)), "conv_dry": round(float(dry_c.mean()), 4) if len(dry_c) else None,
        "raw_p": float(p_wet),
    })

    # H6: Incident exposure rate by speed class (LOW vs HIGH per 1k passages)
    lo_inc = 1000.0 * br_df[br_df["speed_class"] == "LOW_SPEED"]["incidents_count"] / br_df[br_df["speed_class"] == "LOW_SPEED"]["passages_count"]
    hi_inc = 1000.0 * br_df[br_df["speed_class"] == "HIGH_SPEED"]["incidents_count"] / br_df[br_df["speed_class"] == "HIGH_SPEED"]["passages_count"]
    _, p_inc = stats.mannwhitneyu(lo_inc, hi_inc, alternative="two-sided")
    hypotheses.append({
        "id": "H6_low_vs_high_speed_incidents_per_1k",
        "mean_low_inc_per_1k": round(float(lo_inc.mean()), 4), "mean_high_inc_per_1k": round(float(hi_inc.mean()), 4),
        "raw_p": float(p_inc),
    })

    adj_p, sig_by = _benjamini_yekutieli([h["raw_p"] for h in hypotheses], alpha=0.05)
    for h, ap, sg in zip(hypotheses, adj_p, sig_by):
        h["by_fdr_adjusted_p"] = ap
        h["significant_at_fdr_0_05"] = sg

    top_passing_corners = sorted(
        [r for r in registry_records if r["coverage_status"] == "OBSERVABLE_WITH_EVENTS"],
        key=lambda r: r["exposure_normalized_rates"]["overtakes_per_1k_passages_eb"],
        reverse=True,
    )[:15]
    top_true_zeros = sorted(
        [r for r in registry_records if r["coverage_status"] == "OBSERVABLE_TRUE_ZERO"],
        key=lambda r: r["raw_counts"]["passages_count"],
        reverse=True,
    )[:10]

    # Circuit-level summary rollup
    circuit_summary = []
    for (cid, lv), grp in agg.groupby(["circuit_id", "layout_version"]):
        p_sum = int(grp["passages_count"].sum())
        e_sum = int(grp["encounters_count"].sum())
        g_sum = int(grp["genuine_overtakes_cm"].sum())
        i_sum = int(grp["incidents_count"].sum())
        circuit_summary.append({
            "circuit_id": cid,
            "layout_version": lv,
            "corners_registered": int(len(grp)),
            "true_zero_overtake_corners": int((grp["genuine_overtakes_cm"] == 0).sum()),
            "total_passages": p_sum,
            "total_encounters": e_sum,
            "total_genuine_overtakes": g_sum,
            "total_incidents": i_sum,
            "overall_conversion_rate": round(g_sum / max(1, e_sum), 4),
        })

    registry_payload = wrap_research_artifact(
        artifact_id="APEX-FLAGSHIP-P2-CORNER-REGISTRY",
        estimation_scope="WITHIN_CORNER_EXPOSURE_NORMALIZED",
        sample_size_n=int(cm["passages_count"].sum()),
        race_clusters_g=int(races_df["race_id"].nunique()),
        body={
            "position_change_reconciliation": {
                "raw_overtakes_rows": int(len(ov_all)),
                "genuine_on_track_overtakes": int(len(ov_gen)),
                "non_passing_swaps_filtered_pct": round(100.0 * (1.0 - len(ov_gen) / max(1, len(ov_all))), 2),
                "corner_metrics_rows": int(len(cm)),
                "legacy_overlap_entry_lt_min_speed_rows": window_artifact_n,
            },
            "coverage_audit_counts": coverage_counts,
            "empirical_bayes_priors_by_speed_class": {
                k: {"alpha0": v[0], "beta0": v[1], "prior_mean_conversion": round(v[0] / (v[0] + v[1]), 4)}
                for k, v in eb_priors_by_class.items()
            },
            "contextual_hypotheses_by_fdr": hypotheses,
            "top_15_passing_corners_eb": [
                {
                    "corner": f"{x['circuit_id']} ({x['layout_version']}) T{x['corner_number']}",
                    "speed_class": x["corner_profile"]["speed_class"],
                    "passages": x["raw_counts"]["passages_count"],
                    "genuine_overtakes": x["raw_counts"]["genuine_overtakes_count"],
                    "encounters": x["raw_counts"]["encounters_count"],
                    "overtakes_per_1k_eb": x["exposure_normalized_rates"]["overtakes_per_1k_passages_eb"],
                    "eb_conversion": x["exposure_normalized_rates"]["eb_conversion_rate"],
                    "eb_95ci": x["exposure_normalized_rates"]["eb_conversion_95ci"],
                }
                for x in top_passing_corners
            ],
            "top_10_true_zero_overtake_corners": [
                {
                    "corner": f"{x['circuit_id']} ({x['layout_version']}) T{x['corner_number']}",
                    "speed_class": x["corner_profile"]["speed_class"],
                    "passages": x["raw_counts"]["passages_count"],
                    "encounters": x["raw_counts"]["encounters_count"],
                    "incidents": x["raw_counts"]["incidents_count"],
                }
                for x in top_true_zeros
            ],
            "circuit_summary": sorted(circuit_summary, key=lambda c: c["total_genuine_overtakes"], reverse=True),
            "corner_records": registry_records,
        },
        limitations_summary=(
            "Overtake counts distinguish true zeros over >=500 observed passages from geometry-missing venues (e.g. Shanghai). "
            "Legacy DuckDB corner_metrics contains window-overlap artifacts on closely spaced kinks (entry_speed < min_speed); "
            "non-overlapping Voronoi boundaries are provided in `geometry_and_window` for future telemetry rebuilds."
        ),
    )

    if export_registry:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / "corner_intelligence_registry.json").write_text(
            json.dumps(registry_payload, indent=2), encoding="utf-8"
        )
    return registry_payload


if __name__ == "__main__":
    sb = ReadOnlyDevSandbox()
    res = run_programme_2(sb, export_registry=True)
    print(json.dumps({k: v for k, v in res.items() if k not in ("corner_records", "circuit_summary")}, indent=2))
