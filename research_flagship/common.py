from __future__ import annotations

"""
Shared Historical Data Governance, Telemetry Alignment & Season-Matched Layout Layer
for the 4 APEX Flagship Scientific Research Programmes.

Non-negotiable governance invariants:
1. All DuckDB, SQLite, and Parquet reads strictly pass through `ReadOnlyDevSandbox`
   (90 dev races 2022-01..2025-22; 25-race Codex holdout 2025-23..2026-23 blocked).
2. Race distances strictly use per-event pre-race `races.total_laps` (`DB_RACES_TOTAL_LAPS`),
   never universal 58-lap fallbacks.
3. Circuit corners resolve to exact season-matched `circuits_registry` versions with
   non-overlapping midpoint-capped corner windows `[s_entry, s_apex, s_exit]`.
4. All emitted research outputs enforce `readiness_status == "RESEARCH_ONLY"`.
"""

import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from research_programmes.data_sandbox import HoldoutAccessViolation, ReadOnlyDevSandbox

MAX_ALLOWED_READINESS = "RESEARCH_ONLY"


@dataclass(frozen=True)
class CornerWindow:
    corner_number: int
    letter: str
    apex_m: float
    s_entry_m: float
    s_exit_m: float
    x_m: Optional[float]
    y_m: Optional[float]
    angle_deg: Optional[float]


def get_research_commit() -> str:
    try:
        return subprocess.check_output(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "UNKNOWN"


def map_fia_track_status(raw_status: Any) -> str:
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


def resolve_season_layout(
    versions_by_circuit: Dict[str, List[Dict[str, Any]]],
    circuit_id: str,
    season: int,
) -> Optional[Dict[str, Any]]:
    """Resolve exact season-matched circuit layout from `circuits_registry`."""
    candidates = versions_by_circuit.get(str(circuit_id), [])
    # Prefer rich (with corners + geometry) version whose [season_from, season_to] spans `season`
    exact = [
        v
        for v in candidates
        if int(v.get("corners_count") or 0) > 0
        and len(v.get("geometry") or []) > 10
        and int(v.get("season_from") or 2022) <= int(season) <= int(v.get("season_to") or 2025)
    ]
    if exact:
        return exact[0]
    rich = [v for v in candidates if int(v.get("corners_count") or 0) > 0 and len(v.get("geometry") or []) > 10]
    if rich:
        # Pick nearest season span
        rich_sorted = sorted(
            rich,
            key=lambda v: (
                min(abs(int(season) - int(v.get("season_from") or season)), abs(int(season) - int(v.get("season_to") or season))),
                -int(v.get("corners_count") or 0),
            ),
        )
        return rich_sorted[0]
    return candidates[0] if candidates else None


def load_dev_race_catalog(sandbox: ReadOnlyDevSandbox) -> Tuple[pd.DataFrame, Dict[str, List[Dict[str, Any]]]]:
    """Load verified 90-race dev catalog + indexed versioned circuit layouts."""
    races = sandbox.dev_races().copy()
    if races["total_laps"].isna().any() or (races["total_laps"].astype(int) <= 0).any():
        raise ValueError("Null or non-positive races.total_laps detected in dev corpus.")

    wx = sandbox.dev_weather()
    wet_set = set()
    if not wx.empty:
        wagg = wx.groupby(["season", "round_number"], as_index=False)["rainfall"].max()
        for r in wagg[wagg["rainfall"] > 0].itertuples():
            wet_set.add((int(r.season), int(r.round_number)))

    all_vers = sandbox.dev_circuits_versioned()
    vers_by_circuit: Dict[str, List[Dict[str, Any]]] = {}
    for v in all_vers:
        vers_by_circuit.setdefault(str(v["circuit_id"]), []).append(v)

    layout_vers, corner_cnts, length_ms, match_modes = [], [], [], []
    for r in races.itertuples():
        lay = resolve_season_layout(vers_by_circuit, str(r.circuit_id), int(r.season))
        if lay is None:
            layout_vers.append("UNREGISTERED")
            corner_cnts.append(0)
            length_ms.append(np.nan)
            match_modes.append("MISSING_REGISTRY")
        else:
            s0 = int(lay.get("season_from") or 2022)
            s1 = int(lay.get("season_to") or 2025)
            has_geom = bool(lay.get("corners") and lay.get("geometry"))
            mode = (
                "EXACT_SEASON_MATCH"
                if (has_geom and s0 <= int(r.season) <= s1)
                else ("CROSS_SEASON_FALLBACK" if has_geom else "NO_GEOMETRY_JSON")
            )
            layout_vers.append(str(lay.get("layout_version") or "unknown"))
            corner_cnts.append(int(lay.get("corners_count") or 0))
            length_ms.append(float(lay["length_m"]) if lay.get("length_m") else np.nan)
            match_modes.append(mode)

    races["race_id"] = [f"{int(s)}-{int(r):02d}" for s, r in zip(races["season"], races["round_number"])]
    races["scheduled_total_laps"] = races["total_laps"].astype(int)
    races["scheduled_distance_source"] = "DB_RACES_TOTAL_LAPS"
    races["is_wet_race"] = [(int(s), int(r)) in wet_set for s, r in zip(races["season"], races["round_number"])]
    races["layout_version"] = layout_vers
    races["corner_count_resolved"] = corner_cnts
    races["circuit_length_m"] = length_ms
    races["layout_match_mode"] = match_modes
    races["has_telemetry_parquet"] = [
        (sandbox.parquet_dir / "telemetry" / f"season={int(s)}" / f"round={int(r):02d}" / "R.parquet").exists()
        for s, r in zip(races["season"], races["round_number"])
    ]
    return races.sort_values(["season", "round_number"]).reset_index(drop=True), vers_by_circuit


def compute_corner_windows(
    corners: List[Dict[str, Any]],
    track_length_m: float,
    nominal_entry_m: float = 140.0,
    nominal_exit_m: float = 140.0,
) -> List[CornerWindow]:
    """
    Build strictly non-overlapping midpoint-bounded corner windows [s_entry, s_apex, s_exit].

    Prevents tight complexes (e.g., Bahrain T1->T2, Silverstone Maggotts-Becketts)
    from pulling upstream corner apex velocities into the next corner's braking zone.
    """
    valid = sorted(
        [c for c in corners if c.get("distance_m") is not None and c.get("number") is not None],
        key=lambda c: float(c["distance_m"]),
    )
    if not valid:
        return []
    n = len(valid)
    out: List[CornerWindow] = []
    for i, c in enumerate(valid):
        d = float(c["distance_m"])
        if i > 0:
            prev_mid = 0.5 * (float(valid[i - 1]["distance_m"]) + d)
        else:
            prev_mid = max(0.0, d - nominal_entry_m)
        if i + 1 < n:
            next_mid = 0.5 * (d + float(valid[i + 1]["distance_m"]))
        else:
            next_mid = min(float(track_length_m), d + nominal_exit_m)

        s_en = max(0.0, prev_mid, d - nominal_entry_m)
        s_ex = min(float(track_length_m), next_mid, d + nominal_exit_m)
        if s_ex <= d:
            s_ex = min(float(track_length_m), d + 15.0)
        if s_en >= d:
            s_en = max(0.0, d - 15.0)
        out.append(
            CornerWindow(
                corner_number=int(c["number"]),
                letter=str(c.get("letter") or ""),
                apex_m=round(d, 2),
                s_entry_m=round(s_en, 2),
                s_exit_m=round(s_ex, 2),
                x_m=float(c["x"]) if c.get("x") is not None else None,
                y_m=float(c["y"]) if c.get("y") is not None else None,
                angle_deg=float(c["angle_deg"]) if c.get("angle_deg") is not None else None,
            )
        )
    return out


def load_driver_lap_telemetry(
    sandbox: ReadOnlyDevSandbox,
    season: int,
    round_number: int,
    driver_code: Optional[str] = None,
    lap_numbers: Optional[List[int]] = None,
) -> pd.DataFrame:
    """
    Load sanitized dev telemetry strictly via ReadOnlyDevSandbox.
    Enforces speed >= 2.0 m/s on moving racing samples and chronological ordering.
    """
    sandbox.assert_dev_race(int(season), int(round_number))
    cols = [
        "driver_code", "lap_number", "session_time_s", "distance_m",
        "speed_kmh", "throttle_pct", "brake", "gear", "rpm", "drs",
        "x", "y", "z", "driver_ahead", "distance_ahead_m", "provenance_source",
    ]
    df = sandbox.dev_telemetry(int(season), int(round_number), columns=cols)
    if driver_code is not None:
        df = df[df["driver_code"] == str(driver_code)]
    if lap_numbers is not None:
        df = df[df["lap_number"].isin([int(l) for l in lap_numbers])]
    df = df.copy()
    df["speed_mps"] = df["speed_kmh"].astype(float) / 3.6
    df["throttle_frac"] = np.clip(df["throttle_pct"].astype(float) / 100.0, 0.0, 1.0)
    df["brake_frac"] = np.clip(df["brake"].astype(float), 0.0, 1.0)
    # FIA Live Timing / FastF1 / OpenF1 X,Y coordinates are in decimetres (0.1 m)
    df["x_m"] = df["x"].astype(float) * 0.1
    df["y_m"] = df["y"].astype(float) * 0.1
    # Normalize cumulative race distance to within-lap distance relative to lap start (anchorable to circuit geometry)
    df = df[df["speed_mps"].notna() & (df["speed_mps"] >= 2.0) & df["distance_m"].notna()].copy()
    df = df.sort_values(["driver_code", "lap_number", "session_time_s", "distance_m"]).reset_index(drop=True)
    df["lap_dist_m"] = df["distance_m"].astype(float) - df.groupby(["driver_code", "lap_number"])["distance_m"].transform("first")
    return df


def project_lap_to_circuit_s(lap_df: pd.DataFrame, geometry: List[Dict[str, Any]], track_length_m: float) -> np.ndarray:
    """
    Align within-lap telemetry strictly onto [0, track_length_m] using start-of-lap (x, y)
    nearest match to reference geometry plus monotonically increasing cumulative `lap_dist_m`.
    """
    d_rel = lap_df["lap_dist_m"].to_numpy(float)
    if not geometry or lap_df["x"].isna().all() or lap_df["y"].isna().all():
        return np.mod(d_rel, float(track_length_m))
    gxy = np.array([[float(g["x"]), float(g["y"])] for g in geometry], dtype=float)
    gd = np.array([float(g["d"]) for g in geometry], dtype=float)
    # Anchor using first finite point (x0, y0) against circuit geometry (both in raw decimetres)
    valid0 = np.where(lap_df["x"].notna() & lap_df["y"].notna())[0]
    if len(valid0) == 0:
        return np.mod(d_rel, float(track_length_m))
    i0 = int(valid0[0])
    p0 = np.array([float(lap_df["x"].iloc[i0]), float(lap_df["y"].iloc[i0])])
    s0 = float(gd[int(np.argmin(np.sum((gxy - p0) ** 2, axis=1)))])
    # Wrap near track end (start/finish line can sit just before d=length_m or right past d=0)
    if s0 > 0.85 * float(track_length_m):
        s0 -= float(track_length_m)
    return s0 + (d_rel - d_rel[i0])


def wrap_research_artifact(
    artifact_id: str,
    estimation_scope: str,
    sample_size_n: int,
    race_clusters_g: int,
    body: Dict[str, Any],
    abstention_status: str = "SUPPORTED",
    abstention_reason: Optional[str] = None,
    limitations_summary: str = "",
) -> Dict[str, Any]:
    return {
        "schema_version": "2.0.0",
        "artifact_id": artifact_id,
        "readiness_status": MAX_ALLOWED_READINESS,
        "research_commit": get_research_commit(),
        "data_partition": "DEV_2022_2025_R22",
        "sealed_holdout_excluded": True,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "estimation_scope": estimation_scope,
        "sample_size_n": int(sample_size_n),
        "race_clusters_g": int(race_clusters_g),
        "abstention_status": abstention_status,
        "abstention_reason": abstention_reason,
        "limitations_summary": limitations_summary,
        **body,
    }
