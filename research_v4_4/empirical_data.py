from __future__ import annotations

"""
Shared governance, dataset construction, and contract validation utilities for
APEX V4.4 historical empirical validation.

Strictly enforces ReadOnlyDevSandbox (90 dev races 2022-01..2025-22; 25-race Codex
holdout physically stripped & blocked) and authentic race-specific scheduled distances
with zero 58-lap universal fallbacks.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "research_v4_4") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "research_v4_4"))

from research_programmes.data_sandbox import ReadOnlyDevSandbox

ALLOWED_DEV_READINESS = {"EXPERIMENTAL", "RESEARCH_ONLY", "FAILED_VALIDATION"}
CONTRACTS_DIR = REPO_ROOT / "research_v4_4" / "contracts_v4_4"


def map_fia_track_status(raw_status: Any) -> str:
    """Map DuckDB FastF1/OpenF1 compound status codes to PKG-01/PKG-04 domain."""
    if raw_status is None or (isinstance(raw_status, float) and np.isnan(raw_status)):
        return "GREEN"
    s = str(raw_status).strip()
    if "5" in s:
        return "RED"
    if "4" in s:
        return "SC"
    if "6" in s or "7" in s:
        return "VSC"
    if "2" in s:
        return "YELLOW"
    return "GREEN"


def load_verified_dev_races(sandbox: ReadOnlyDevSandbox) -> pd.DataFrame:
    """Load 90 dev races with verified race-specific scheduled distances and wet flags."""
    races = sandbox.dev_races().copy()
    if races["total_laps"].isna().any() or (races["total_laps"].astype(int) <= 0).any():
        bad = races[races["total_laps"].isna() | (races["total_laps"].astype(int) <= 0)]
        raise ValueError(f"Missing/invalid race-specific total_laps in dev partition: {bad[['season', 'round_number']]}")

    wx = sandbox.dev_weather()
    wet_set = set()
    if not wx.empty:
        wet_rows = wx.groupby(["season", "round_number"], as_index=False)["rainfall"].max()
        for r in wet_rows[wet_rows["rainfall"] > 0].itertuples():
            wet_set.add((int(r.season), int(r.round_number)))

    laps = sandbox.dev_laps(clean_green_only=False)
    lap_max = laps.groupby(["season", "round_number"], as_index=False)["lap_number"].max().rename(columns={"lap_number": "actual_max_lap"})

    races["race_id"] = races.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    races["scheduled_total_laps"] = races["total_laps"].astype(int)
    races["scheduled_distance_source"] = "DB_RACES_TOTAL_LAPS"
    races["is_wet_race"] = [(int(r.season), int(r.round_number)) in wet_set for r in races.itertuples()]
    races = races.merge(lap_max, on=["season", "round_number"], how="left")
    races["has_telemetry_parquet"] = [
        (sandbox.parquet_dir / "telemetry" / f"season={int(r.season)}" / f"round={int(r.round_number):02d}" / "R.parquet").exists()
        for r in races.itertuples()
    ]
    return races.sort_values(["season", "round_number"]).reset_index(drop=True)


def extract_clean_stint_laps(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> pd.DataFrame:
    """
    Build clean dry green-flag racing laps strictly within 90 dev races:
    - Excludes wet races and non-dry compounds
    - Causal running-prior median outlier guard (< 1.07x prior clean median per race-driver)
    - Separates P1 (interval_s == 0.0 -> leader clean air) and excludes missing interval_s rows
    - Uses exact per-race scheduled_total_laps (zero 58-lap fallback)
    """
    laps = sandbox.dev_laps(clean_green_only=False).copy()
    laps["race_id"] = laps.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    meta_cols = races_df[["race_id", "circuit_id", "scheduled_total_laps", "is_wet_race", "race_date"]].copy()
    laps = laps.merge(meta_cols, on="race_id", how="inner")

    laps["status_mapped"] = laps["track_status"].map(map_fia_track_status)
    dry = laps[
        (~laps["is_wet_race"])
        & (laps["lap_time_ms"].between(55000, 145000))
        & (~laps["is_pit_in_lap"].fillna(False))
        & (~laps["is_pit_out_lap"].fillna(False))
        & (laps["status_mapped"] == "GREEN")
        & (laps["compound"].isin(["SOFT", "MEDIUM", "HARD"]))
        & (laps["tyre_life"].notna())
        & (laps["tyre_life"] >= 1)
        & (laps["lap_number"] >= 3)
        & (laps["lap_number"] <= laps["scheduled_total_laps"])
        & (laps["position"].notna())
        & (laps["position"] >= 1)
    ].copy()

    dry["lap_s"] = dry["lap_time_ms"] / 1000.0
    dry = dry.sort_values(["race_id", "driver_code", "lap_number"]).copy()
    prior_med = dry.groupby(["race_id", "driver_code"])["lap_s"].transform(lambda s: s.expanding().median().shift(1))
    dry = dry[prior_med.isna() | (dry["lap_s"] <= prior_med * 1.07)].copy()

    # Keep valid position==1 (interval_s may be 0.0) or follower rows with finite interval_s > 0
    valid_int = (dry["position"] == 1) | (dry["interval_s"].notna() & (dry["interval_s"] > 0.0))
    dry = dry[valid_int].copy()
    dry["interval_ahead_s"] = np.where(dry["position"] == 1, np.nan, dry["interval_s"].astype(float))
    dry["is_traffic_lt_1_5"] = ((dry["position"] > 1) & (dry["interval_ahead_s"] < 1.5)).astype(float)
    dry["stint_key"] = dry["race_id"] + "_" + dry["driver_code"].astype(str) + "_" + dry["stint"].fillna(1).astype(int).astype(str)
    return dry.reset_index(drop=True)


def validate_against_v4_4_contract(payload: Dict[str, Any], contract_file: str) -> Dict[str, Any]:
    """Verify contract required keys & strict RESEARCH_ONLY ceiling (no promotion allowed)."""
    cpath = CONTRACTS_DIR / contract_file
    schema = json.loads(cpath.read_text(encoding="utf-8"))
    env = json.loads((CONTRACTS_DIR / "shared_envelope.json").read_text(encoding="utf-8"))

    missing_contract = [k for k in schema.get("required", []) if k not in payload]
    missing_env = [k for k in env.get("required", []) if k not in payload]
    rstat = payload.get("readiness_status")
    bad_readiness = rstat not in ALLOWED_DEV_READINESS
    return {
        "contract_file": contract_file,
        "valid": (not missing_contract) and (not missing_env) and (not bad_readiness),
        "missing_contract_fields": missing_contract,
        "missing_envelope_fields": missing_env,
        "readiness_status": rstat,
    }
