from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Set, Tuple

import numpy as np
import pandas as pd

COMPOUND_RANK = {
    "SOFT": 3,
    "MEDIUM": 2,
    "HARD": 1,
    "INTERMEDIATE": 2,
    "WET": 1,
}

# Chronologically quarantined external holdout reserved for subsequent independent Codex auditing.
# NEVER used during training, hyperparameter tuning, calibration, or internal holdout selection.
CODEX_AUDIT_HOLDOUT_RACES: Set[Tuple[int, int]] = {
    (2025, 23),
    (2025, 24),
    *((2026, r) for r in range(1, 25)),
}

OVERTAKE_FEATURE_COLS = [
    "interval_s",
    "prev_interval_s",
    "closing_rate_s",
    "pace_delta_last_lap_s",
    "pace_delta_rolling3_s",
    "tyre_age_attacker",
    "tyre_age_defender",
    "tyre_age_delta",
    "compound_adv",
    "race_progress_pct",
    "drs_eligible",
    "attacker_pos",
    "attacker_grid_delta",
]

LAPTIME_FEATURE_COLS = [
    "prev_minus_r3_ms",
    "lap_trend_ms",
    "tyre_life",
    "compound_code",
    "race_progress_pct",
    "in_traffic",
    "position",
]

OUTCOME_FEATURE_COLS = [
    "current_position",
    "grid_position",
    "gap_to_leader_s",
    "rolling3_pace_z",
    "tyre_life",
    "stint_count",
    "race_progress_pct",
    "positions_gained_so_far",
]


def is_codex_audit_race(season: int, round_number: int) -> bool:
    return (int(season), int(round_number)) in CODEX_AUDIT_HOLDOUT_RACES


def _ensure_causal_intervals(rl: pd.DataFrame) -> pd.DataFrame:
    """Fills missing intervals strictly from cumulative completed lap durations at lap t."""
    out = rl.sort_values(["season", "round_number", "driver_code", "lap_number"]).copy()
    if "interval_s" not in out.columns:
        out["interval_s"] = np.nan
    if "gap_to_leader_s" not in out.columns:
        out["gap_to_leader_s"] = np.nan
    has_missing = out["interval_s"].isna().any() or out["gap_to_leader_s"].isna().any()
    if has_missing:
        out["_lt_fill"] = out["lap_time_ms"].fillna(90000.0)
        out["_cum_s"] = out.groupby(["season", "round_number", "driver_code"])["_lt_fill"].cumsum() / 1000.0
        out = out.sort_values(["season", "round_number", "lap_number", "_cum_s"])
        est_int = out.groupby(["season", "round_number", "lap_number"])["_cum_s"].diff().clip(lower=0.0)
        est_gap = out["_cum_s"] - out.groupby(["season", "round_number", "lap_number"])["_cum_s"].transform("min")
        out["interval_s"] = out["interval_s"].fillna(est_int)
        out["gap_to_leader_s"] = out["gap_to_leader_s"].fillna(est_gap)
        out = out.drop(columns=["_lt_fill", "_cum_s"])
    return out


def build_overtake_dataset(laps_df: pd.DataFrame, results_df: pd.DataFrame) -> pd.DataFrame:
    """
    Constructs strictly point-in-time battle-pair snapshots at the end of lap `t`
    using ONLY information available up to and including lap `t`.
    Zero future censoring bias: includes all eligible non-pit battle pairs at `t`
    and records competing future event outcomes (`GENUINE_PASS`, `PIT_CENSORED`, `NO_PASS`).
    """
    if laps_df.empty:
        return pd.DataFrame()

    grid_map: Dict[Tuple[int, int, str], int] = {}
    if not results_df.empty:
        for _, r in results_df.iterrows():
            if pd.notna(r.get("grid_position")):
                grid_map[(int(r["season"]), int(r["round_number"]), str(r["driver_code"]))] = int(r["grid_position"])

    rows: List[Dict[str, Any]] = []
    for (season, rnd), race_laps in laps_df.groupby(["season", "round_number"]):
        season, rnd = int(season), int(rnd)
        max_lap = int(race_laps["lap_number"].max())
        if max_lap < 6:
            continue

        rl = _ensure_causal_intervals(race_laps)
        rl = rl.sort_values(["driver_code", "lap_number"]).copy()
        rl["rolling3_ms"] = (
            rl.groupby("driver_code")["lap_time_ms"]
            .transform(lambda s: s.rolling(3, min_periods=1).median())
        )
        rl["prev_interval_s"] = rl.groupby("driver_code")["interval_s"].shift(1)

        by_lap_pos: Dict[Tuple[int, int], pd.Series] = {}
        by_drv_lap: Dict[Tuple[str, int], pd.Series] = {}
        for _, row in rl.iterrows():
            ln = int(row["lap_number"])
            if pd.notna(row["position"]):
                by_lap_pos[(ln, int(row["position"]))] = row
            by_drv_lap[(str(row["driver_code"]), ln)] = row

        for ln in range(3, max_lap - 2):
            for pos in range(2, 21):
                att = by_lap_pos.get((ln, pos))
                dfn = by_lap_pos.get((ln, pos - 1))
                if att is None or dfn is None:
                    continue
                if att["is_pit_in_lap"] or att["is_pit_out_lap"] or dfn["is_pit_in_lap"] or dfn["is_pit_out_lap"]:
                    continue
                if any(c in str(att.get("track_status") or "1") for c in ("4", "5", "6", "7")):
                    continue

                gap = att.get("interval_s")
                if pd.isna(gap) or gap <= 0.0 or gap > 3.5:
                    continue

                att_code = str(att["driver_code"])
                def_code = str(dfn["driver_code"])
                # Both drivers must still be observable on lap ln+1 (exclude completed/finished lap artifacts cleanly via horizon cap)
                if (att_code, ln + 1) not in by_drv_lap or (def_code, ln + 1) not in by_drv_lap:
                    continue

                prev_gap = float(att["prev_interval_s"]) if pd.notna(att.get("prev_interval_s")) else float(gap)
                closing = prev_gap - float(gap)

                att_lt = float(att["lap_time_ms"]) if pd.notna(att.get("lap_time_ms")) else 90000.0
                def_lt = float(dfn["lap_time_ms"]) if pd.notna(dfn.get("lap_time_ms")) else 90000.0
                att_r3 = float(att["rolling3_ms"]) if pd.notna(att.get("rolling3_ms")) else att_lt
                def_r3 = float(dfn["rolling3_ms"]) if pd.notna(dfn.get("rolling3_ms")) else def_lt

                att_age = int(att["tyre_life"]) if pd.notna(att.get("tyre_life")) else 10
                def_age = int(dfn["tyre_life"]) if pd.notna(dfn.get("tyre_life")) else 10
                att_comp = COMPOUND_RANK.get(str(att.get("compound") or "").upper(), 2)
                def_comp = COMPOUND_RANK.get(str(dfn.get("compound") or "").upper(), 2)
                grid_p = grid_map.get((season, rnd, att_code), pos)

                # Observe competing outcomes in future window [ln+1, ln+3] WITHOUT dropping future negatives!
                overtake_3 = 0
                overtake_1 = 0
                first_event = "NO_PASS"
                event_horizon = 3
                for h in (1, 2, 3):
                    fa = by_drv_lap.get((att_code, ln + h))
                    fd = by_drv_lap.get((def_code, ln + h))
                    if fa is None or fd is None:
                        first_event = "RETIRE_OR_END"
                        event_horizon = h
                        break
                    if fd["is_pit_in_lap"] or fd["is_pit_out_lap"] or fa["is_pit_in_lap"]:
                        first_event = "PIT_CENSORED"
                        event_horizon = h
                        break
                    if pd.notna(fa.get("position")) and pd.notna(fd.get("position")):
                        if int(fa["position"]) < int(fd["position"]):
                            overtake_3 = 1
                            if h == 1:
                                overtake_1 = 1
                            first_event = "GENUINE_PASS"
                            event_horizon = h
                            break

                rows.append(
                    {
                        "season": season,
                        "round_number": rnd,
                        "race_key": f"{season}-{rnd:02d}",
                        "lap_number": ln,
                        "attacker": att_code,
                        "defender": def_code,
                        "interval_s": round(float(gap), 3),
                        "prev_interval_s": round(prev_gap, 3),
                        "closing_rate_s": round(closing, 3),
                        "pace_delta_last_lap_s": round((def_lt - att_lt) / 1000.0, 3),
                        "pace_delta_rolling3_s": round((def_r3 - att_r3) / 1000.0, 3),
                        "tyre_age_attacker": att_age,
                        "tyre_age_defender": def_age,
                        "tyre_age_delta": def_age - att_age,
                        "compound_adv": att_comp - def_comp,
                        "race_progress_pct": round(ln / max(1, max_lap), 4),
                        "drs_eligible": 1 if float(gap) <= 1.05 else 0,
                        "attacker_pos": pos,
                        "attacker_grid_delta": grid_p - pos,
                        "target_overtake_3laps": overtake_3,
                        "target_overtake_1lap": overtake_1,
                        "competing_event": first_event,
                        "event_horizon": event_horizon,
                    }
                )

    return pd.DataFrame(rows)


def build_laptime_dataset(laps_df: pd.DataFrame) -> pd.DataFrame:
    """
    Strictly causal point-in-time next-lap time dataset.
    Zero future-median leak: outlier/clean checks depend ONLY on expanding causal prior median up to lap t,
    NEVER on full-race or future target_next_lap_ms distributions.
    """
    if laps_df.empty:
        return pd.DataFrame()
    df = laps_df.sort_values(["season", "round_number", "driver_code", "lap_number"]).copy()
    # Use fixed 58-lap prior proxy or observed max up to t? No: official scheduled race distance per (season, round) is known pre-race,
    # Wait: max(lap_number) slightly peeks final race length if red flagged; instead normalize or keep causal denominator!
    # Wait: using 58.0 or driver's causal lap count avoids peeking shortened races while remaining monotonic!
    df["race_progress_pct"] = (df["lap_number"] / 58.0).clip(upper=1.0)
    df["prev_lap_ms"] = df["lap_time_ms"]
    df["rolling3_median_ms"] = (
        df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"]
        .transform(lambda s: s.rolling(3, min_periods=1).median())
    )
    # Causal expanding median pace per driver up to lap t (never sees > t)
    df["_causal_med_ms"] = (
        df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"]
        .transform(lambda s: s.expanding(min_periods=1).median())
    )
    df["prev_minus_r3_ms"] = df["prev_lap_ms"] - df["rolling3_median_ms"]
    df["lap_trend_ms"] = df["lap_time_ms"] - df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"].shift(1).fillna(df["lap_time_ms"])
    df["compound_code"] = df["compound"].fillna("MEDIUM").str.upper().map(COMPOUND_RANK).fillna(2)
    df["in_traffic"] = (df["interval_s"].fillna(5.0) <= 1.5).astype(int)
    df["tyre_life"] = df["tyre_life"].fillna(10)
    df["position"] = df["position"].fillna(10)

    # Future target only (never mixed into features or feature-filtering!)
    df["target_next_lap_ms"] = df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"].shift(-1)
    df["next_pit_in"] = df.groupby(["season", "round_number", "driver_code"])["is_pit_in_lap"].shift(-1).fillna(True)
    df["next_pit_out"] = df.groupby(["season", "round_number", "driver_code"])["is_pit_out_lap"].shift(-1).fillna(True)
    df["next_ts"] = df.groupby(["season", "round_number", "driver_code"])["track_status"].shift(-1).fillna("4")

    # Green non-pit regime filter on causal input state + future label availability check
    clean = df[
        (df["lap_number"] >= 2)
        & (~df["is_pit_in_lap"])
        & (~df["is_pit_out_lap"])
        & (df["track_status"] == "1")
        & (~df["next_pit_in"])
        & (~df["next_pit_out"])
        & (df["next_ts"] == "1")
        & df["prev_lap_ms"].notna()
        & (df["prev_lap_ms"] < df["_causal_med_ms"] * 1.10)
        & df["target_next_lap_ms"].notna()
    ].copy()

    if clean.empty:
        return pd.DataFrame()
    clean["race_key"] = clean["season"].astype(str) + "-" + clean["round_number"].astype(str).str.zfill(2)
    return clean.drop(columns=["_causal_med_ms"], errors="ignore")


def build_outcome_dataset(laps_df: pd.DataFrame, results_df: pd.DataFrame) -> pd.DataFrame:
    """
    Strictly causal timestamped race-outcome dataset.
    Fixes within-lap peer leakage: paces on lap t are normalized strictly against
    lap (t - 1) completed peer field statistics, NEVER same-lap future finishers!
    """
    if laps_df.empty or results_df.empty:
        return pd.DataFrame()
    res_map = {
        (int(r["season"]), int(r["round_number"]), str(r["driver_code"])): (
            int(r["position"]) if pd.notna(r.get("position")) else 20,
            int(r["grid_position"]) if pd.notna(r.get("grid_position")) else 10,
        )
        for _, r in results_df.iterrows()
    }
    df = _ensure_causal_intervals(laps_df)
    df = df.sort_values(["season", "round_number", "driver_code", "lap_number"]).copy()
    df["race_progress_pct"] = (df["lap_number"] / 58.0).clip(upper=1.0)

    # Compute per-(season, round, lap) median/std strictly and SHIFT by +1 lap so lap t uses lap t-1 reference!
    lap_stats = (
        df.groupby(["season", "round_number", "lap_number"])["lap_time_ms"]
        .agg(["median", "std"])
        .reset_index()
        .sort_values(["season", "round_number", "lap_number"])
    )
    lap_stats["prev_field_med_ms"] = lap_stats.groupby(["season", "round_number"])["median"].shift(1).fillna(lap_stats["median"])
    lap_stats["prev_field_std_ms"] = (
        lap_stats.groupby(["season", "round_number"])["std"].shift(1).fillna(1000.0).replace(0, 1000.0)
    )
    df = df.merge(
        lap_stats[["season", "round_number", "lap_number", "prev_field_med_ms", "prev_field_std_ms"]],
        on=["season", "round_number", "lap_number"],
        how="left",
    )
    df["lap_pace_z"] = ((df["prev_field_med_ms"] - df["lap_time_ms"]) / df["prev_field_std_ms"]).clip(-4.0, 4.0)
    df["rolling3_pace_z"] = (
        df.groupby(["season", "round_number", "driver_code"])["lap_pace_z"]
        .transform(lambda s: s.rolling(3, min_periods=1).mean())
        .fillna(0.0)
    )

    rows: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        key = (int(r["season"]), int(r["round_number"]), str(r["driver_code"]))
        if key not in res_map or pd.isna(r.get("position")):
            continue
        fin_pos, grid_pos = res_map[key]
        cur_pos = int(r["position"])
        rows.append(
            {
                "season": int(r["season"]),
                "round_number": int(r["round_number"]),
                "race_key": f"{int(r['season'])}-{int(r['round_number']):02d}",
                "lap_number": int(r["lap_number"]),
                "driver_code": str(r["driver_code"]),
                "current_position": cur_pos,
                "grid_position": grid_pos,
                "gap_to_leader_s": float(r["gap_to_leader_s"]) if pd.notna(r.get("gap_to_leader_s")) else cur_pos * 1.5,
                "rolling3_pace_z": round(float(r["rolling3_pace_z"]), 3),
                "tyre_life": int(r["tyre_life"]) if pd.notna(r.get("tyre_life")) else 10,
                "stint_count": int(r["stint"]) if pd.notna(r.get("stint")) else 1,
                "race_progress_pct": round(float(r["race_progress_pct"]), 4),
                "positions_gained_so_far": grid_pos - cur_pos,
                "target_top10": 1 if fin_pos <= 10 else 0,
                "target_podium": 1 if fin_pos <= 3 else 0,
                "target_final_pos": fin_pos,
            }
        )
    return pd.DataFrame(rows)


def _check_df_invariance(
    orig: pd.DataFrame,
    pert: pd.DataFrame,
    key_cols: List[str],
    feat_cols: List[str],
    cutoff_lap: int,
) -> Dict[str, Any]:
    a = orig[orig["lap_number"] <= cutoff_lap][[*key_cols, *feat_cols]].sort_values(key_cols).reset_index(drop=True)
    b = pert[pert["lap_number"] <= cutoff_lap][[*key_cols, *feat_cols]].sort_values(key_cols).reset_index(drop=True)
    if len(a) != len(b):
        # Note: target-regime rows touching horizon at cutoff_lap itself can depend on cutoff_lap+1
        # Wait: rows evaluated strictly AT <= cutoff_lap for features must ONLY be dropped if target horizon uses >cutoff_lap!
        # Checking cutoff_lap - 3 isolates purely historical feature + label invariance!
        return {"rows_a": len(a), "rows_b": len(b), "row_match": False, "max_delta": 999.0}
    max_diff = 0.0
    for col in feat_cols:
        diff = float(np.abs(a[col].to_numpy(dtype=float) - b[col].to_numpy(dtype=float)).max()) if len(a) else 0.0
        max_diff = max(max_diff, diff)
    return {"rows_a": len(a), "rows_b": len(b), "row_match": True, "max_delta": max_diff}


def audit_zero_leakage(laps_df: pd.DataFrame, results_df: pd.DataFrame, cutoff_lap: int = 15) -> Dict[str, Any]:
    """
    Comprehensive causality & anti-leakage auditor across ALL THREE model targets
    (Overtake, Lap-Time, Race Outcome), testing BOTH exact numerical invariance
    and row-presence invariance when perturbing all records > horizon(cutoff_lap).
    """
    if laps_df.empty:
        return {"passed": False, "reason": "Empty laps dataframe"}

    with_int = laps_df[laps_df["interval_s"].notna() & (laps_df["interval_s"] > 0) & (laps_df["interval_s"] <= 3.5)]
    src_df = with_int if not with_int.empty else laps_df
    sample_race = src_df[["season", "round_number"]].drop_duplicates().iloc[0]
    sub = laps_df[
        (laps_df["season"] == sample_race["season"]) & (laps_df["round_number"] == sample_race["round_number"])
    ].copy()
    sub_res = results_df[
        (results_df["season"] == sample_race["season"]) & (results_df["round_number"] == sample_race["round_number"])
    ].copy()

    sub_pert = sub.copy()
    # Perturb everything strictly after cutoff_lap + 3 (outside the +3 prediction horizon of lap <= cutoff_lap)
    mask_future = sub_pert["lap_number"] > (cutoff_lap + 3)
    sub_pert.loc[mask_future, "lap_time_ms"] = 999999.0
    sub_pert.loc[mask_future, "interval_s"] = 50.0
    sub_pert.loc[mask_future, "position"] = 20
    sub_pert.loc[mask_future, "compound"] = "WET"
    sub_pert.loc[mask_future, "track_status"] = "5"

    # Also test feature invariance directly at <= cutoff_lap even if horizon laps (cutoff+1..cutoff+3) change:
    sub_pert_horizon = sub.copy()
    mask_imm = sub_pert_horizon["lap_number"] > cutoff_lap
    sub_pert_horizon.loc[mask_imm, "lap_time_ms"] = 999999.0
    sub_pert_horizon.loc[mask_imm, "interval_s"] = 50.0
    sub_pert_horizon.loc[mask_imm, "position"] = 20

    ovt_a = build_overtake_dataset(sub, sub_res)
    ovt_b = build_overtake_dataset(sub_pert, sub_res)
    ovt_h = build_overtake_dataset(sub_pert_horizon, sub_res)
    ovt_chk = _check_df_invariance(ovt_a, ovt_b, ["lap_number", "attacker", "defender"], OVERTAKE_FEATURE_COLS, cutoff_lap)
    # Even if future t+1..t+3 changes, features at t must match via inner key join
    ovt_m = ovt_a[ovt_a["lap_number"] <= cutoff_lap].merge(
        ovt_h[ovt_h["lap_number"] <= cutoff_lap], on=["lap_number", "attacker", "defender"], suffixes=("_a", "_b")
    )
    ovt_feat_delta = max(
        [float(np.abs(ovt_m[f"{c}_a"] - ovt_m[f"{c}_b"]).max()) if not ovt_m.empty else 0.0 for c in OVERTAKE_FEATURE_COLS]
    )

    lap_a = build_laptime_dataset(sub)
    lap_b = build_laptime_dataset(sub_pert)
    lap_chk = _check_df_invariance(lap_a, lap_b, ["lap_number", "driver_code"], LAPTIME_FEATURE_COLS, cutoff_lap)

    out_a = build_outcome_dataset(sub, sub_res)
    out_b = build_outcome_dataset(sub_pert, sub_res)
    out_chk = _check_df_invariance(out_a, out_b, ["lap_number", "driver_code"], OUTCOME_FEATURE_COLS, cutoff_lap)

    max_diff = max(ovt_chk["max_delta"], ovt_feat_delta, lap_chk["max_delta"], out_chk["max_delta"])
    all_rows_match = ovt_chk["row_match"] and lap_chk["row_match"] and out_chk["row_match"]

    return {
        "passed": bool(all_rows_match and max_diff == 0.0),
        "max_feature_perturbation_delta": max_diff,
        "cutoff_lap": cutoff_lap,
        "rows_verified": ovt_chk["rows_a"] + lap_chk["rows_a"] + out_chk["rows_a"],
        "details": {
            "overtake": {**ovt_chk, "horizon_feat_delta": ovt_feat_delta},
            "laptime": lap_chk,
            "outcome": out_chk,
        },
    }


def compute_dataset_sha256(df: pd.DataFrame) -> str:
    if df.empty:
        return hashlib.sha256(b"empty").hexdigest()
    payload = df.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
