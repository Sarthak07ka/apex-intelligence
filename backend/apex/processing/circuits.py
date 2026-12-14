from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


def classify_corner_speed(min_speed_kmh: Optional[float]) -> str:
    if min_speed_kmh is None or np.isnan(min_speed_kmh):
        return "UNKNOWN"
    if min_speed_kmh < 115.0:
        return "LOW_SPEED"
    if min_speed_kmh < 185.0:
        return "MEDIUM_SPEED"
    return "HIGH_SPEED"


class CircuitIntelligenceEngine:
    """Computes per-corner analytics, cross-corner opportunity networks, and circuit fingerprints."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def build_corner_metrics_for_race(
        self, season: int, round_number: int, circuit_id: str, tel_df: pd.DataFrame
    ) -> int:
        circuit = self.sqlite.get_circuit(circuit_id)
        if not circuit or not circuit.get("corners") or tel_df.empty:
            return 0

        corners = sorted(circuit["corners"], key=lambda c: c["distance_m"])
        length_m = circuit.get("length_m") or float(tel_df["distance_m"].max() or 5000.0)

        # Fetch encounters, overtakes, and incidents for this race
        encounters = self.duck.query(
            "SELECT * FROM competitive_encounters WHERE season=? AND round_number=?",
            [season, round_number],
        )
        overtakes = self.duck.query(
            "SELECT * FROM overtakes WHERE season=? AND round_number=?",
            [season, round_number],
        )
        incidents = self.duck.query(
            "SELECT * FROM incidents WHERE season=? AND round_number=?",
            [season, round_number],
        )

        # Track lap-relative distance within a lap: FastF1 Distance in get_telemetry() across multiple laps
        # is cumulative across the whole session or per-lap depending on call; normalize modulo track length if needed
        # Actually FastF1 pick_drivers().get_telemetry() resets Distance per lap? No, Distance is cumulative across dlaps!
        # Wait: let's check using relative_distance * length_m or modulo!
        if "relative_distance" in tel_df.columns and tel_df["relative_distance"].notna().any():
            # relative_distance in multi-lap get_telemetry() increases across race; fractional part or per-lap reset
            # Let's compute lap-local distance reliably by subtracting min(distance_m) per (driver_code, lap_number)!
            d_local = tel_df["distance_m"] - tel_df.groupby(["driver_code", "lap_number"])["distance_m"].transform("min")
            tel = tel_df.assign(lap_dist_m=d_local)
        else:
            tel = tel_df.assign(lap_dist_m=tel_df["distance_m"] % max(length_m, 1.0))

        rows: List[Dict[str, Any]] = []
        for c in corners:
            cnum = int(c["number"])
            cdist = float(c["distance_m"])
            entry_lo, entry_hi = cdist - 120.0, cdist - 25.0
            apex_lo, apex_hi = cdist - 25.0, cdist + 25.0
            exit_lo, exit_hi = cdist + 25.0, cdist + 130.0

            entry_sub = tel[(tel["lap_dist_m"] >= entry_lo) & (tel["lap_dist_m"] < entry_hi)]
            apex_sub = tel[(tel["lap_dist_m"] >= apex_lo) & (tel["lap_dist_m"] <= apex_hi)]
            exit_sub = tel[(tel["lap_dist_m"] > exit_lo) & (tel["lap_dist_m"] <= exit_hi)]

            passages = int(apex_sub[["driver_code", "lap_number"]].drop_duplicates().shape[0]) if not apex_sub.empty else 0

            entry_p50 = float(entry_sub["speed_kmh"].median()) if not entry_sub.empty else None
            entry_p90 = float(entry_sub["speed_kmh"].quantile(0.9)) if not entry_sub.empty else None
            min_p50 = float(apex_sub.groupby(["driver_code", "lap_number"])["speed_kmh"].min().median()) if not apex_sub.empty else None
            exit_p50 = float(exit_sub["speed_kmh"].median()) if not exit_sub.empty else None
            exit_p90 = float(exit_sub["speed_kmh"].quantile(0.9)) if not exit_sub.empty else None

            # Estimate peak braking deceleration (g) in entry zone
            braking_g = None
            if not entry_sub.empty and len(entry_sub) > 5:
                brake_pct = float(entry_sub["brake"].mean()) if "brake" in entry_sub.columns else 0.0
                if entry_p50 and min_p50 and entry_p50 > min_p50:
                    # v^2 - u^2 = 2 a s over ~80m braking zone
                    v1 = entry_p50 / 3.6
                    v2 = min_p50 / 3.6
                    a_ms2 = (v1 * v1 - v2 * v2) / (2.0 * 75.0)
                    braking_g = round(max(0.0, min(6.5, a_ms2 / 9.81)), 2) if brake_pct > 0.05 else round(max(0.0, a_ms2 / 9.81), 2)

            enc_here = [e for e in encounters if e.get("conversion_corner") == cnum or e.get("origin_corner") == cnum]
            enc_origin = [e for e in encounters if e.get("origin_corner") == cnum]
            ov_here = [o for o in overtakes if o.get("completion_corner") == cnum]
            genuine_here = [o for o in ov_here if o.get("is_genuine_on_track")]
            failed_here = [e for e in encounters if e.get("conversion_corner") == cnum and not e.get("converted")]
            inc_here = [i for i in incidents if i.get("corner_number") == cnum]

            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "circuit_id": circuit_id,
                    "corner_number": cnum,
                    "passages_count": passages,
                    "encounters_count": len(enc_here),
                    "overtake_candidates_count": len(ov_here),
                    "genuine_overtakes_count": len(genuine_here),
                    "failed_opportunities_count": len(failed_here),
                    "opportunity_creation_count": len(enc_origin),
                    "incidents_count": len(inc_here),
                    "entry_speed_p50": round(entry_p50, 1) if entry_p50 is not None and not np.isnan(entry_p50) else None,
                    "min_speed_p50": round(min_p50, 1) if min_p50 is not None and not np.isnan(min_p50) else None,
                    "exit_speed_p50": round(exit_p50, 1) if exit_p50 is not None and not np.isnan(exit_p50) else None,
                    "entry_speed_p90": round(entry_p90, 1) if entry_p90 is not None and not np.isnan(entry_p90) else None,
                    "exit_speed_p90": round(exit_p90, 1) if exit_p90 is not None and not np.isnan(exit_p90) else None,
                    "braking_peak_g": braking_g,
                }
            )

        if rows:
            # Enrich circuit geometry speed heatmap from median telemetry speed at nearest track points
            if circuit.get("geometry") and "x" in tel.columns and "y" in tel.columns:
                valid_xy = tel.dropna(subset=["x", "y", "speed_kmh"])
                if not valid_xy.empty:
                    samp = valid_xy.iloc[:: max(1, len(valid_xy) // 1800)]
                    s_xy = samp[["x", "y"]].to_numpy(dtype=float)
                    s_spd = samp["speed_kmh"].to_numpy(dtype=float)
                    enriched_geom = []
                    for g in circuit["geometry"]:
                        dists = np.linalg.norm(s_xy - np.array([g["x"], g["y"]]), axis=1)
                        near = dists < 350.0
                        spd_val = float(np.median(s_spd[near])) if np.any(near) else g.get("speed", 180.0)
                        enriched_geom.append({**g, "speed": round(spd_val, 1)})
                    circuit["geometry"] = enriched_geom
                    self.sqlite.upsert_circuit(circuit)

            df = pd.DataFrame(rows)
            return self.duck.upsert_df(
                "corner_metrics",
                df,
                delete_where="season=? AND round_number=? AND circuit_id=?",
                params=[season, round_number, circuit_id],
            )
        return 0

    def get_opportunity_network(self, circuit_id: str) -> Dict[str, Any]:
        """Builds directed origin_corner -> conversion_corner opportunity attribution network."""
        circuit = self.sqlite.get_circuit(circuit_id)
        encounters = self.duck.query(
            """
            SELECT origin_corner, conversion_corner,
                   COUNT(*) AS total_encounters,
                   SUM(CASE WHEN converted THEN 1 ELSE 0 END) AS converted_count,
                   AVG(closing_rate_sps) AS avg_closing_rate,
                   AVG(confidence) AS avg_confidence
            FROM competitive_encounters
            WHERE circuit_id = ? AND origin_corner IS NOT NULL AND conversion_corner IS NOT NULL
            GROUP BY origin_corner, conversion_corner
            ORDER BY total_encounters DESC
            """,
            [circuit_id],
        )
        overtakes = self.duck.query(
            """
            SELECT origin_corner, completion_corner,
                   COUNT(*) AS pass_count,
                   AVG(speed_delta_kmh) AS avg_speed_delta
            FROM overtakes
            WHERE circuit_id = ? AND is_genuine_on_track = TRUE
              AND origin_corner IS NOT NULL AND completion_corner IS NOT NULL
            GROUP BY origin_corner, completion_corner
            ORDER BY pass_count DESC
            """,
            [circuit_id],
        )
        corner_stats = self.duck.query(
            """
            SELECT corner_number,
                   SUM(passages_count) AS passages,
                   SUM(encounters_count) AS encounters,
                   SUM(genuine_overtakes_count) AS genuine_overtakes,
                   SUM(failed_opportunities_count) AS failed_opportunities,
                   SUM(opportunity_creation_count) AS creations,
                   SUM(incidents_count) AS incidents,
                   AVG(entry_speed_p50) AS entry_speed_p50,
                   AVG(min_speed_p50) AS min_speed_p50,
                   AVG(exit_speed_p50) AS exit_speed_p50,
                   AVG(braking_peak_g) AS braking_peak_g
            FROM corner_metrics
            WHERE circuit_id = ?
            GROUP BY corner_number
            ORDER BY corner_number
            """,
            [circuit_id],
        )
        return {
            "circuit": circuit,
            "corner_stats": corner_stats,
            "encounter_edges": encounters,
            "overtake_edges": overtakes,
        }

    def get_circuit_fingerprint(self, circuit_id: str) -> Dict[str, Any]:
        stats = self.duck.query(
            """
            SELECT corner_number,
                   AVG(min_speed_p50) AS min_speed,
                   AVG(entry_speed_p50) AS entry_speed,
                   AVG(exit_speed_p50) AS exit_speed,
                   AVG(braking_peak_g) AS braking_g,
                   SUM(genuine_overtakes_count) AS overtakes,
                   SUM(encounters_count) AS encounters,
                   SUM(passages_count) AS passages
            FROM corner_metrics
            WHERE circuit_id = ?
            GROUP BY corner_number
            """,
            [circuit_id],
        )
        if not stats:
            return {"circuit_id": circuit_id, "supported": False, "dimensions": {}}

        min_speeds = [s["min_speed"] for s in stats if s["min_speed"] is not None]
        braking_gs = [s["braking_g"] for s in stats if s["braking_g"] is not None]
        total_corners = max(1, len(min_speeds))
        low_pct = sum(1 for v in min_speeds if v < 115) / total_corners
        med_pct = sum(1 for v in min_speeds if 115 <= v < 185) / total_corners
        high_pct = sum(1 for v in min_speeds if v >= 185) / total_corners
        total_enc = sum(s["encounters"] or 0 for s in stats)
        total_ov = sum(s["overtakes"] or 0 for s in stats)
        total_pass = max(1, sum(s["passages"] or 0 for s in stats))

        return {
            "circuit_id": circuit_id,
            "supported": True,
            "sample_corners": len(stats),
            "dimensions": {
                "low_speed_emphasis": round(low_pct, 3),
                "medium_speed_emphasis": round(med_pct, 3),
                "high_speed_emphasis": round(high_pct, 3),
                "braking_severity": round(min(1.0, (float(np.mean(braking_gs)) if braking_gs else 2.0) / 5.5), 3),
                "traction_sensitivity": round(min(1.0, low_pct * 0.8 + med_pct * 0.3), 3),
                "opportunity_creation_rate": round(min(1.0, (total_enc / total_pass) * 20.0), 3),
                "passing_conversion_rate": round(total_ov / max(1, total_enc), 3),
                "passing_difficulty": round(1.0 - min(1.0, total_ov / max(1, total_enc)), 3),
            },
        }
