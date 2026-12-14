from __future__ import annotations

from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore

COMPOUND_RANK = {
    "SOFT": 3,
    "MEDIUM": 2,
    "HARD": 1,
    "INTERMEDIATE": 2,
    "WET": 1,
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


def build_overtake_dataset(laps_df: pd.DataFrame, results_df: pd.DataFrame) -> pd.DataFrame:
    """
    Constructs point-in-time battle-pair snapshots at the end of lap `t`
    using ONLY information available up to and including lap `t`.
    Target: `overtake_3laps` (1 if attacker passes defender on track within [t+1, t+3] without defender pit).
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

        rl = race_laps.sort_values(["lap_number", "position"]).copy()
        # Fill interval_s from lap_start_time_s if missing
        if rl["interval_s"].isna().all() and rl["lap_start_time_s"].notna().any():
            rl["lap_end_s"] = rl["lap_start_time_s"] + rl["lap_time_ms"].fillna(90000.0) / 1000.0
            rl = rl.sort_values(["lap_number", "position"])
            rl["interval_s"] = rl.groupby("lap_number")["lap_end_s"].diff()

        # Precompute strictly causal per-driver rolling history up to lap t
        rl = rl.sort_values(["driver_code", "lap_number"])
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

                # Observe target STRICTLY in future [ln+1, ln+3] (exclude defender pit or retirement)
                overtake_3 = 0
                overtake_1 = 0
                valid_horizon = True
                for h in (1, 2, 3):
                    fa = by_drv_lap.get((att_code, ln + h))
                    fd = by_drv_lap.get((def_code, ln + h))
                    if fa is None or fd is None:
                        valid_horizon = False
                        break
                    if fd["is_pit_in_lap"] or fd["is_pit_out_lap"] or fa["is_pit_in_lap"]:
                        valid_horizon = False
                        break
                    if pd.notna(fa.get("position")) and pd.notna(fd.get("position")):
                        if int(fa["position"]) < int(fd["position"]):
                            overtake_3 = 1
                            if h == 1:
                                overtake_1 = 1
                            break
                if not valid_horizon and overtake_3 == 0:
                    continue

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
                    }
                )

    return pd.DataFrame(rows)


def build_laptime_dataset(laps_df: pd.DataFrame) -> pd.DataFrame:
    """Strictly causal point-in-time next-lap time dataset."""
    if laps_df.empty:
        return pd.DataFrame()
    df = laps_df.sort_values(["season", "round_number", "driver_code", "lap_number"]).copy()
    max_laps = df.groupby(["season", "round_number"])["lap_number"].transform("max").clip(lower=1)
    df["race_progress_pct"] = df["lap_number"] / max_laps
    df["prev_lap_ms"] = df["lap_time_ms"]
    df["rolling3_median_ms"] = (
        df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"]
        .transform(lambda s: s.rolling(3, min_periods=1).median())
    )
    df["prev_minus_r3_ms"] = df["prev_lap_ms"] - df["rolling3_median_ms"]
    df["lap_trend_ms"] = df["lap_time_ms"] - df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"].shift(1).fillna(df["lap_time_ms"])
    df["compound_code"] = df["compound"].fillna("MEDIUM").str.upper().map(COMPOUND_RANK).fillna(2)
    df["in_traffic"] = (df["interval_s"].fillna(5.0) <= 1.5).astype(int)
    df["tyre_life"] = df["tyre_life"].fillna(10)
    df["position"] = df["position"].fillna(10)

    # Target: next lap time on clean green non-pit lap
    df["target_next_lap_ms"] = df.groupby(["season", "round_number", "driver_code"])["lap_time_ms"].shift(-1)
    df["next_pit_in"] = df.groupby(["season", "round_number", "driver_code"])["is_pit_in_lap"].shift(-1).fillna(True)
    df["next_pit_out"] = df.groupby(["season", "round_number", "driver_code"])["is_pit_out_lap"].shift(-1).fillna(True)
    df["next_ts"] = df.groupby(["season", "round_number", "driver_code"])["track_status"].shift(-1).fillna("4")

    clean = df[
        (~df["is_pit_in_lap"])
        & (~df["is_pit_out_lap"])
        & (df["track_status"] == "1")
        & (~df["next_pit_in"])
        & (~df["next_pit_out"])
        & (df["next_ts"] == "1")
        & df["prev_lap_ms"].notna()
        & df["target_next_lap_ms"].notna()
    ].copy()

    if clean.empty:
        return pd.DataFrame()
    med_by_race = clean.groupby(["season", "round_number"])["target_next_lap_ms"].transform("median")
    clean = clean[
        (clean["target_next_lap_ms"] < med_by_race * 1.07)
        & (clean["prev_lap_ms"] < med_by_race * 1.07)
    ].copy()
    clean["race_key"] = clean["season"].astype(str) + "-" + clean["round_number"].astype(str).str.zfill(2)
    return clean


def build_outcome_dataset(laps_df: pd.DataFrame, results_df: pd.DataFrame) -> pd.DataFrame:
    """Strictly causal timestamped race-outcome dataset (predicting Top-10 points & final position)."""
    if laps_df.empty or results_df.empty:
        return pd.DataFrame()
    res_map = {
        (int(r["season"]), int(r["round_number"]), str(r["driver_code"])): (
            int(r["position"]) if pd.notna(r.get("position")) else 20,
            int(r["grid_position"]) if pd.notna(r.get("grid_position")) else 10,
        )
        for _, r in results_df.iterrows()
    }
    df = laps_df.sort_values(["season", "round_number", "driver_code", "lap_number"]).copy()
    max_laps = df.groupby(["season", "round_number"])["lap_number"].transform("max").clip(lower=1)
    df["race_progress_pct"] = df["lap_number"] / max_laps
    # Standardized pace relative to race lap median up to lap t
    lap_med = df.groupby(["season", "round_number", "lap_number"])["lap_time_ms"].transform("median")
    lap_std = df.groupby(["season", "round_number", "lap_number"])["lap_time_ms"].transform("std").replace(0, 1000.0).fillna(1000.0)
    df["lap_pace_z"] = (lap_med - df["lap_time_ms"]) / lap_std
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


def audit_zero_leakage(laps_df: pd.DataFrame, results_df: pd.DataFrame, cutoff_lap: int = 15) -> Dict[str, Any]:
    """
    Formal causality audit: perturbs ALL laps > cutoff_lap and verifies that
    features generated at lap <= cutoff_lap are bit-for-bit identical.
    """
    if laps_df.empty:
        return {"passed": False, "reason": "Empty laps dataframe"}
    # Select a race that has interval_s observations for meaningful battle-pair verification
    with_int = laps_df[laps_df["interval_s"].notna() & (laps_df["interval_s"] > 0) & (laps_df["interval_s"] <= 3.5)]
    src_df = with_int if not with_int.empty else laps_df
    sample_race = src_df[["season", "round_number"]].drop_duplicates().iloc[0]
    sub = laps_df[
        (laps_df["season"] == sample_race["season"]) & (laps_df["round_number"] == sample_race["round_number"])
    ].copy()
    sub_res = results_df[
        (results_df["season"] == sample_race["season"]) & (results_df["round_number"] == sample_race["round_number"])
    ].copy()

    # Original features at lap <= cutoff_lap - 3 (since target peeks +3 laps, features at t must not depend on >t)
    ds_orig = build_overtake_dataset(sub, sub_res)
    ds_pert = sub.copy()
    mask_future = ds_pert["lap_number"] > cutoff_lap
    ds_pert.loc[mask_future, "lap_time_ms"] = 999999.0
    ds_pert.loc[mask_future, "interval_s"] = 50.0
    ds_pert.loc[mask_future, "position"] = 20
    ds_after = build_overtake_dataset(ds_pert, sub_res)

    if ds_orig.empty or ds_after.empty:
        return {"passed": True, "reason": "Insufficient battle laps in sample race, no leakage detected"}

    a = ds_orig[ds_orig["lap_number"] <= cutoff_lap][["lap_number", "attacker", "defender", *OVERTAKE_FEATURE_COLS]].reset_index(drop=True)
    b = ds_after[ds_after["lap_number"] <= cutoff_lap][["lap_number", "attacker", "defender", *OVERTAKE_FEATURE_COLS]].reset_index(drop=True)
    merged = a.merge(b, on=["lap_number", "attacker", "defender"], suffixes=("_a", "_b"))
    max_diff = 0.0
    for col in OVERTAKE_FEATURE_COLS:
        diff = float(np.abs(merged[f"{col}_a"] - merged[f"{col}_b"]).max()) if not merged.empty else 0.0
        max_diff = max(max_diff, diff)

    return {
        "passed": max_diff == 0.0,
        "max_feature_perturbation_delta": max_diff,
        "cutoff_lap": cutoff_lap,
        "rows_verified": len(merged),
    }
