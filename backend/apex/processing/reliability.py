from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore


MECHANICAL_STATUS_KEYWORDS = (
    "engine",
    "gearbox",
    "power unit",
    "hydraulics",
    "brakes",
    "suspension",
    "overheating",
    "turbo",
    "ers",
    "electrical",
    "fuel",
    "mechanical",
    "water pressure",
    "oil",
    "retired",
)


class ReliabilityIntelligenceEngine:
    """
    Constructor & Power-Unit reliability analytics and component allocation stress estimator
    derived from historical session_results finish classifications and incident exposure.
    """

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def get_constructor_reliability(self, season: Optional[int] = None) -> List[Dict[str, Any]]:
        where = "WHERE session_code='R'" + (" AND season = ?" if season is not None else "")
        params = [season] if season is not None else []
        df = self.duck.query_df(
            f"""
            SELECT season, round_number, driver_code, constructor_id, constructor_name,
                   status, laps_completed, points
            FROM session_results
            {where}
            ORDER BY season, round_number
            """,
            params,
        )
        if df.empty:
            return []

        def is_finished(st: str) -> bool:
            s = str(st or "").lower()
            return s == "finished" or s.startswith("+") or "lap" in s

        def is_mechanical(st: str) -> bool:
            s = str(st or "").lower()
            if is_finished(s):
                return False
            return any(k in s for k in MECHANICAL_STATUS_KEYWORDS)

        df["finished"] = df["status"].apply(is_finished)
        df["mechanical_dnf"] = df["status"].apply(is_mechanical)
        df["other_dnf"] = (~df["finished"]) & (~df["mechanical_dnf"])

        grp_cols = ["season", "constructor_id"] if season is not None else ["constructor_id"]
        out: List[Dict[str, Any]] = []
        for keys, grp in df.groupby(grp_cols):
            cid = keys[1] if season is not None else keys
            seas = int(keys[0]) if season is not None else None
            n_starts = int(len(grp))
            n_mech = int(grp["mechanical_dnf"].sum())
            n_other = int(grp["other_dnf"].sum())
            n_fin = int(grp["finished"].sum())
            races_c = int(grp[["season", "round_number"]].drop_duplicates().shape[0])
            # Approximate seasonal PU allocation cycle load (4 ICE/MGU-H/TC/MGU-K allowed per season baseline)
            pu_stress_idx = round(min(1.5, races_c / 24.0 * (1.0 + (n_mech / max(1, n_starts)) * 2.5)), 3)
            out.append(
                {
                    "season": seas,
                    "constructor_id": str(cid),
                    "constructor_name": str(grp["constructor_name"].iloc[-1]),
                    "car_starts": n_starts,
                    "finishes": n_fin,
                    "mechanical_dnfs": n_mech,
                    "collision_other_dnfs": n_other,
                    "finish_rate": round(n_fin / max(1, n_starts), 4),
                    "mechanical_dnf_rate": round(n_mech / max(1, n_starts), 4),
                    "estimated_pu_stress_index": pu_stress_idx,
                    "sample_races": races_c,
                }
            )
        out.sort(key=lambda r: (-r["mechanical_dnf_rate"], -r["car_starts"]))
        return out

    def get_lap_survival_curve(self, season: Optional[int] = None) -> List[Dict[str, Any]]:
        """Empirical Kaplan-Meier style race completion survival curve across distance bins."""
        where = "WHERE session_code='R'" + (" AND season = ?" if season is not None else "")
        params = [season] if season is not None else []
        df = self.duck.query_df(
            f"""
            SELECT season, round_number, laps_completed, status
            FROM session_results
            {where}
            """,
            params,
        )
        races = self.duck.query_df("SELECT season, round_number, total_laps FROM races WHERE total_laps IS NOT NULL")
        if df.empty or races.empty:
            return []
        merged = df.merge(races, on=["season", "round_number"], how="inner")
        merged = merged[merged["total_laps"] > 10]
        if merged.empty:
            return []
        merged["pct_completed"] = np.clip(merged["laps_completed"].fillna(0) / merged["total_laps"], 0.0, 1.0)
        curve = []
        for pct in [0.1, 0.25, 0.5, 0.75, 0.9, 0.98]:
            surv = float((merged["pct_completed"] >= pct).mean())
            curve.append({"race_distance_pct": int(pct * 100), "survival_prob": round(surv, 4), "sample_starts": int(len(merged))})
        return curve
