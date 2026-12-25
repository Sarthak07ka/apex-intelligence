from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.processing.canonical import (
    CLASSIFIED,
    COLLISION,
    DNS,
    DSQ,
    MECHANICAL,
    NC,
    RETIRED_UNKNOWN,
    WITHDRAWN,
    normalize_classification,
    normalize_constructor_id,
)
from apex.regulations import get_season_regulations


F1_POINTS_TABLE = [25.0, 18.0, 15.0, 12.0, 10.0, 8.0, 6.0, 4.0, 2.0, 1.0] + [0.0] * 12


def smooth_expected_points(pos: float) -> float:
    """Continuous piecewise-linear F1 points curve (eliminates integer rounding cliffs)."""
    p = max(1.0, min(20.0, float(pos)))
    lo = int(math.floor(p))
    hi = min(20, lo + 1)
    frac = p - lo
    return F1_POINTS_TABLE[lo - 1] * (1.0 - frac) + F1_POINTS_TABLE[hi - 1] * frac


def classify_reliability_status(status: Optional[str]) -> str:
    """Canonical reliability bucket; generic Retired stays UNKNOWN_RETIREMENT."""
    cls = normalize_classification(status)
    if cls == RETIRED_UNKNOWN:
        return "UNKNOWN_RETIREMENT"
    return cls


class ReliabilityIntelligenceEngine:
    """
    Constructor & Power-Unit reliability analytics and component allocation stress estimator
    derived from historical session_results finish classifications and incident exposure.
    """

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self._duck = duck

    @property
    def duck(self) -> DuckStore:
        if self._duck is None:
            self._duck = DuckStore()
        return self._duck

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

        df["constructor_canonical"] = df["constructor_id"].apply(normalize_constructor_id)
        df["classification"] = df["status"].apply(classify_reliability_status)
        df["is_non_start"] = df["classification"].isin([DNS, WITHDRAWN, DSQ])
        df["is_dsq"] = df["classification"] == DSQ
        df["is_dns"] = df["classification"] == DNS
        df["is_nc"] = df["classification"] == NC
        df["finished"] = df["classification"] == CLASSIFIED
        df["mechanical_dnf"] = df["classification"] == MECHANICAL
        df["collision_dnf"] = df["classification"] == COLLISION
        df["unknown_retirement"] = df["classification"] == "UNKNOWN_RETIREMENT"
        df["other_dnf"] = (~df["is_non_start"]) & (~df["finished"]) & (~df["mechanical_dnf"])

        grp_cols = ["season", "constructor_canonical"] if season is not None else ["constructor_canonical"]
        out: List[Dict[str, Any]] = []
        for keys, grp in df.groupby(grp_cols):
            cid = keys[1] if season is not None else keys
            seas = int(keys[0]) if season is not None else None
            started_grp = grp[~grp["is_non_start"]]
            n_starts = int(len(started_grp))
            n_excl = int(grp["is_non_start"].sum())
            n_dsq = int(grp["is_dsq"].sum())
            n_dns = int(grp["is_dns"].sum())
            n_nc = int(grp["is_nc"].sum())
            n_mech = int(started_grp["mechanical_dnf"].sum())
            n_unk = int(started_grp["unknown_retirement"].sum())
            n_other = int(started_grp["other_dnf"].sum())
            n_fin = int(started_grp["finished"].sum())
            races_c = int(started_grp[["season", "round_number"]].drop_duplicates().shape[0])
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
                    "unknown_retirements": n_unk,
                    "dsq_count": n_dsq,
                    "dns_count": n_dns,
                    "nc_count": n_nc,
                    "excluded_non_starts": n_excl,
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

    def compute_grid_penalty(
        self, season: int, component_type: str, elements_used_so_far: int, concurrent_other_penalty_places: int = 0
    ) -> Dict[str, Any]:
        reg = get_season_regulations(season)
        pool = reg.component_limits
        lmap = {
            "ICE": pool.ice, "TC": pool.tc, "MGU_H": pool.mgu_h, "MGU_K": pool.mgu_k,
            "ES": pool.es, "CE": pool.ce, "EXHAUST": pool.exhaust,
            "PU_ANCILLARIES": pool.pu_ancillaries, "GEARBOX": pool.gearbox_rnc,
        }
        limit = lmap.get(component_type.upper())
        if limit is None:
            return {"regulated": False, "season": season, "component_type": component_type, "status": "COMPONENT_NOT_REGULATED_IN_SEASON"}
        next_el = elements_used_so_far + 1
        if next_el <= limit:
            own_pen = 0
        elif next_el == limit + 1:
            own_pen = pool.first_excess_penalty_places
        else:
            own_pen = pool.subsequent_excess_penalty_places
        total_pen = own_pen + max(0, concurrent_other_penalty_places)
        back_of_grid = total_pen > pool.back_of_grid_threshold_places
        return {
            "regulated": True,
            "season": season,
            "component_type": component_type.upper(),
            "pool_limit": limit,
            "next_element_number": next_el,
            "own_penalty_places": own_pen,
            "total_cumulative_penalty_places": total_pen,
            "triggers_back_of_grid": back_of_grid,
        }

    def optimize_component_replacement(
        self,
        constructor_id: str,
        current_unit_races: int,
        remaining_races: int = 5,
        expected_base_points_per_race: float = 10.0,
        grid_penalty_spots: int = 10,
        season: int = 2026,
        component_type: str = "ICE",
        baseline_finish_pos: float = 5.0,
        elements_used_so_far: int = 3,
    ) -> Dict[str, Any]:
        """
        Evaluates expected championship points trade-off using continuous piecewise-linear points,
        multi-race cumulative survival horizon (1 - (1 - p)^H), FIA 2026/2027 PU caps, and explicit
        separation between observed constructor DNF rate and hypothetical failure assumptions.
        """
        canonical_cid = normalize_constructor_id(constructor_id)
        stats_list = self.get_constructor_reliability(season=None)
        match = next((s for s in stats_list if s["constructor_id"] == canonical_cid), None)
        emp_dnf = float(match["mechanical_dnf_rate"]) if match else None
        base_dnf = emp_dnf if emp_dnf is not None else 0.045

        def race_dnf_prob(unit_age: int) -> float:
            scale_factor = 1.0 + 0.22 * max(0, unit_age - 4) ** 1.25
            return float(np.clip(base_dnf * scale_factor, 0.01, 0.45))

        e_clean = smooth_expected_points(baseline_finish_pos)
        eff_drop = min(20.0 - baseline_finish_pos, float(grid_penalty_spots))
        e_penalized = smooth_expected_points(baseline_finish_pos + eff_drop * 0.42)
        pen_loss_ratio = max(0.0, (e_clean - e_penalized) / max(1.0, e_clean))

        surv_keep = 1.0
        ev_keep = 0.0
        for k in range(remaining_races):
            p_k = race_dnf_prob(current_unit_races + k)
            surv_keep *= (1.0 - p_k)
            ev_keep += expected_base_points_per_race * (1.0 - p_k)

        p_cum_fail = round(1.0 - surv_keep, 4)
        ev_replace_now = (
            max(0.0, expected_base_points_per_race * (1.0 - pen_loss_ratio)) * (1.0 - race_dnf_prob(1))
            + sum(expected_base_points_per_race * (1.0 - race_dnf_prob(1 + k)) for k in range(1, remaining_races))
        )
        reg_pen = self.compute_grid_penalty(season, component_type, elements_used_so_far=elements_used_so_far)
        return {
            "constructor_id": canonical_cid,
            "current_unit_races": current_unit_races,
            "remaining_races": remaining_races,
            "empirical_observed_dnf_rate": round(emp_dnf, 4) if emp_dnf is not None else None,
            "scenario_assumed_dnf_rate": round(base_dnf, 4),
            "scenario_inputs_provenance": "HYPOTHETICAL_SCENARIO_INPUT",
            "regulation_context": reg_pen,
            "cumulative_horizon_failure_prob": p_cum_fail,
            "current_race_dnf_hazard": round(race_dnf_prob(current_unit_races), 4),
            "ev_keep_points": round(ev_keep, 2),
            "ev_replace_now_points": round(ev_replace_now, 2),
            "net_gain_replace_now": round(ev_replace_now - ev_keep, 2),
            "recommendation": "REPLACE_NOW" if ev_replace_now > ev_keep else "HOLD_EXISTING_ALLOCATION",
        }
