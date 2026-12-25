from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore


class DriverConstructorIntelligence:
    """Computes multidimensional Driver Performance DNA and Constructor Weakness Explorer analytics."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def build_driver_profiles(self, season: Optional[int] = None) -> int:
        where_s = "WHERE season = ?" if season is not None else ""
        params = [season] if season is not None else []
        seasons_rows = self.duck.query(f"SELECT DISTINCT season FROM session_results {where_s} ORDER BY season", params)
        total_upserted = 0

        for sr in seasons_rows:
            s = int(sr["season"])
            res = self.duck.query_df(
                "SELECT * FROM session_results WHERE season=? AND session_code='R'", [s]
            )
            q_res = self.duck.query_df(
                "SELECT driver_code, position AS q_pos, q1_ms, q2_ms, q3_ms FROM session_results WHERE season=? AND session_code='Q'",
                [s],
            )
            laps = self.duck.query_df(
                """
                SELECT round_number, driver_code, constructor_id, lap_number, lap_time_ms,
                       is_pit_in_lap, is_pit_out_lap, track_status, compound, tyre_life
                FROM laps
                WHERE season=? AND session_code='R' AND lap_time_ms IS NOT NULL
                """,
                [s],
            )
            enc = self.duck.query_df(
                "SELECT attacker, defender, converted, defended FROM competitive_encounters WHERE season=?",
                [s],
            )
            ov = self.duck.query_df(
                "SELECT attacker, defender, is_genuine_on_track FROM overtakes WHERE season=? AND is_genuine_on_track = TRUE",
                [s],
            )
            if res.empty:
                continue

            # Compute per-race z-scores of clean lap times so machinery + circuit differences are standardized per race
            clean_laps = pd.DataFrame()
            if not laps.empty:
                meds = laps.groupby("round_number")["lap_time_ms"].transform("median")
                clean_laps = laps[
                    (~laps["is_pit_in_lap"])
                    & (~laps["is_pit_out_lap"])
                    & (laps["track_status"] == "1")
                    & (laps["lap_time_ms"] < meds * 1.06)
                ].copy()
                if not clean_laps.empty:
                    race_mean = clean_laps.groupby("round_number")["lap_time_ms"].transform("mean")
                    race_std = clean_laps.groupby("round_number")["lap_time_ms"].transform("std").replace(0, 1000.0).fillna(1000.0)
                    clean_laps["pace_z"] = (race_mean - clean_laps["lap_time_ms"]) / race_std  # higher = faster

            # Teammate-relative race pace residual (controls for car competitiveness!)
            tm_pace_map: Dict[str, float] = {}
            if not clean_laps.empty:
                con_round_mean = clean_laps.groupby(["round_number", "constructor_id"])["lap_time_ms"].transform("mean")
                clean_laps["tm_delta_ms"] = con_round_mean - clean_laps["lap_time_ms"]
                tm_pace_map = clean_laps.groupby("driver_code")["tm_delta_ms"].mean().to_dict()

            # Qualifying z-score from grid/qualifying position (None when unobserved)
            q_map: Dict[str, Optional[float]] = {}
            if not q_res.empty:
                for drv, grp in q_res.groupby("driver_code"):
                    q_map[str(drv)] = round(float((10.5 - grp["q_pos"].dropna().mean()) / 5.5), 3) if grp["q_pos"].notna().any() else None

            profiles: List[Dict[str, Any]] = []
            for drv, grp in res.groupby("driver_code"):
                drv = str(drv)
                d_name = str(grp["driver_name"].iloc[-1])
                con_id = str(grp["constructor_id"].iloc[-1])
                races_cnt = int(grp["round_number"].nunique())

                d_laps = clean_laps[clean_laps["driver_code"] == drv] if not clean_laps.empty else pd.DataFrame()
                sample_laps = len(d_laps)
                race_pace_z = round(float(d_laps["pace_z"].mean()), 3) if sample_laps > 0 else None
                # Consistency: inverse of intra-stint lap time std (normalized 0-1); None when insufficient laps
                if sample_laps >= 5:
                    std_z = float(d_laps["pace_z"].std() or 0.5)
                    consistency: Optional[float] = round(max(0.1, min(0.99, 1.0 - std_z * 0.45)), 3)
                else:
                    consistency = None

                # Overtaking / Encounter stats
                att_enc = enc[enc["attacker"] == drv] if not enc.empty else pd.DataFrame()
                def_enc = enc[enc["defender"] == drv] if not enc.empty else pd.DataFrame()
                opp_creation = round(len(att_enc) / max(1, races_cnt), 2) if not enc.empty else None
                opp_conv = round(float(att_enc["converted"].mean()), 3) if len(att_enc) >= 2 else None
                def_ret = round(float(def_enc["defended"].mean()), 3) if len(def_enc) >= 2 else None

                # Uncertainty radius decreases with sqrt(sample_laps)
                unc = (
                    round(min(0.45, max(0.05, 1.4 / np.sqrt(max(10, sample_laps + races_cnt * 5)))), 3)
                    if sample_laps > 0
                    else None
                )

                # Corner, braking, traction, traffic, and tyre-slope scores remain None until
                # direct telemetry / stint-degradation inputs exist (never fabricated from global pace).
                profiles.append(
                    {
                        "season": s,
                        "driver_code": drv,
                        "driver_name": d_name,
                        "constructor_id": con_id,
                        "races_count": races_cnt,
                        "qualifying_pace_z": q_map.get(drv),
                        "race_pace_z": race_pace_z,
                        "consistency_score": consistency,
                        "braking_score": None,
                        "high_speed_corner_score": None,
                        "low_speed_corner_score": None,
                        "traction_exit_score": None,
                        "tyre_management_score": None,
                        "opportunity_creation_rate": opp_creation,
                        "opportunity_conversion_rate": opp_conv,
                        "defensive_retention_rate": def_ret,
                        "traffic_management_score": None,
                        "wet_adaptability_score": None,  # Populated only when wet samples exist
                        "uncertainty_radius": unc,
                        "sample_laps": sample_laps,
                    }
                )

            if profiles:
                total_upserted += self.duck.upsert_df(
                    "driver_profiles",
                    pd.DataFrame(profiles),
                    delete_where="season=?",
                    params=[s],
                )
        return total_upserted

    def get_constructor_weaknesses(self, season: Optional[int] = None) -> List[Dict[str, Any]]:
        """Constructor Weakness Explorer: identifies recurring empirical weaknesses with caveats."""
        where_s = "AND season = ?" if season is not None else ""
        params = [season] if season is not None else []
        res = self.duck.query_df(
            f"""
            SELECT season, round_number, constructor_id, constructor_name,
                   grid_position, position, points, status
            FROM session_results
            WHERE session_code = 'R' {where_s}
            """,
            params,
        )
        q_res = self.duck.query_df(
            f"""
            SELECT season, round_number, constructor_id, position AS q_pos
            FROM session_results
            WHERE session_code = 'Q' {where_s}
            """,
            params,
        )
        enc = self.duck.query_df(
            f"SELECT attacker_constructor, defender_constructor, converted, defended FROM competitive_encounters WHERE 1=1 {where_s}",
            params,
        )
        laps = self.duck.query_df(
            f"""
            SELECT constructor_id, pit_duration_ms
            FROM laps
            WHERE session_code='R' AND pit_duration_ms IS NOT NULL {where_s}
            """,
            params,
        )
        if res.empty:
            return []

        out: List[Dict[str, Any]] = []
        for con_id, grp in res.groupby("constructor_id"):
            con_id = str(con_id)
            con_name = str(grp["constructor_name"].iloc[-1])
            starts = len(grp)
            avg_grid = float(grp["grid_position"].dropna().mean()) if grp["grid_position"].notna().any() else None
            avg_fin = float(grp["position"].dropna().mean()) if grp["position"].notna().any() else None
            dnf_rate = float((~grp["status"].str.contains("Finished|Lap", case=False, na=False)).mean())

            att_e = enc[enc["attacker_constructor"] == con_id] if not enc.empty else pd.DataFrame()
            def_e = enc[enc["defender_constructor"] == con_id] if not enc.empty else pd.DataFrame()
            conv_rate = float(att_e["converted"].mean()) if len(att_e) >= 3 else None
            def_rate = float(def_e["defended"].mean()) if len(def_e) >= 3 else None

            pit_df = laps[laps["constructor_id"] == con_id] if not laps.empty else pd.DataFrame()
            med_pit_s = round(float(pit_df["pit_duration_ms"].median()) / 1000.0, 2) if len(pit_df) >= 3 else None

            weaknesses: List[Dict[str, Any]] = []
            if avg_grid is not None and avg_fin is not None and (avg_fin - avg_grid) > 0.7:
                weaknesses.append(
                    {
                        "area": "QUALIFYING_TO_RACE_CONVERSION",
                        "metric": f"+{avg_fin - avg_grid:.2f} avg positions lost (Grid P{avg_grid:.1f} -> Finish P{avg_fin:.1f})",
                        "sample_size": starts,
                        "alternative_explanation": "Single-lap qualifying setup bias, tyre thermal degradation in traffic, or higher DNF rate.",
                    }
                )
            if dnf_rate > 0.14 and starts >= 10:
                weaknesses.append(
                    {
                        "area": "RELIABILITY_OR_ATTRITION",
                        "metric": f"{dnf_rate * 100:.1f}% non-finish rate across {starts} entries",
                        "sample_size": starts,
                        "alternative_explanation": "Includes lap-1 racing incidents as well as mechanical retirements.",
                    }
                )
            if def_rate is not None and def_rate < 0.55:
                weaknesses.append(
                    {
                        "area": "DEFENSIVE_VULNERABILITY",
                        "metric": f"{def_rate * 100:.1f}% defensive retention across {len(def_e)} competitive encounters",
                        "sample_size": len(def_e),
                        "alternative_explanation": "May reflect straight-line drag trim or conservative strategy stints on older tyres.",
                    }
                )
            if conv_rate is not None and conv_rate < 0.25:
                weaknesses.append(
                    {
                        "area": "OPPORTUNITY_CONVERSION",
                        "metric": f"{conv_rate * 100:.1f}% pass conversion across {len(att_e)} attacking encounters",
                        "sample_size": len(att_e),
                        "alternative_explanation": "Cars running high-downforce trim struggle on straights despite strong corner proximity.",
                    }
                )

            out.append(
                {
                    "constructor_id": con_id,
                    "constructor_name": con_name,
                    "race_entries": starts,
                    "total_points": round(float(grp["points"].sum()), 1),
                    "avg_grid": round(avg_grid, 2) if avg_grid is not None else None,
                    "avg_finish": round(avg_fin, 2) if avg_fin is not None else None,
                    "dnf_rate": round(dnf_rate, 3),
                    "attack_conversion_rate": round(conv_rate, 3) if conv_rate is not None else None,
                    "defensive_retention_rate": round(def_rate, 3) if def_rate is not None else None,
                    "median_pit_lane_s": med_pit_s,
                    "identified_weaknesses": weaknesses,
                }
            )

        out.sort(key=lambda x: x["total_points"], reverse=True)
        return out
