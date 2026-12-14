from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


class TelemetryEngine:
    """Multi-driver distance/time-aligned telemetry comparison and corner performance extractor."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def compare_lap_telemetry(
        self,
        season: int,
        round_number: int,
        drivers: List[str],
        lap_number: Optional[int] = None,
        session_code: str = "R",
        points: int = 240,
    ) -> Dict[str, Any]:
        if not drivers:
            return {"supported": False, "reason": "No drivers specified", "series": {}}

        if not self.duck.telemetry_path(season, round_number, session_code).exists():
            return {
                "supported": False,
                "reason": "Telemetry parquet not yet acquired for this session.",
                "series": {},
            }

        drivers = [d.upper() for d in drivers[:4]]
        placeholders = ", ".join(["?"] * len(drivers))

        # Pick fastest clean lap per driver if lap_number not specified
        chosen_laps: Dict[str, int] = {}
        if lap_number is not None:
            for d in drivers:
                chosen_laps[d] = lap_number
        else:
            rows = self.duck.query(
                f"""
                SELECT driver_code, lap_number, lap_time_ms
                FROM laps
                WHERE season=? AND round_number=? AND session_code=?
                  AND driver_code IN ({placeholders})
                  AND lap_time_ms IS NOT NULL AND is_pit_in_lap = FALSE AND is_pit_out_lap = FALSE
                ORDER BY lap_time_ms ASC
                """,
                [season, round_number, session_code, *drivers],
            )
            for r in rows:
                dc = str(r["driver_code"])
                if dc not in chosen_laps:
                    chosen_laps[dc] = int(r["lap_number"])

        if not chosen_laps:
            return {"supported": False, "reason": "No matching laps found", "series": {}}

        series: Dict[str, Any] = {}
        max_dist = 0.0
        raw_traces: Dict[str, pd.DataFrame] = {}

        for drv, ln in chosen_laps.items():
            df = self.duck.query_telemetry_parquet(
                season,
                round_number,
                session_code,
                sql_where="driver_code = ? AND lap_number = ?",
                params=[drv, ln],
            )
            if df.empty:
                continue
            df = df.sort_values("session_time_s").copy()
            d0 = float(df["distance_m"].min())
            df["lap_dist_m"] = df["distance_m"] - d0
            df["rel_time_s"] = df["session_time_s"] - float(df["session_time_s"].iloc[0])
            df = df.drop_duplicates(subset=["lap_dist_m"]).sort_values("lap_dist_m")
            if df["lap_dist_m"].max() > 100:
                max_dist = max(max_dist, float(df["lap_dist_m"].max()))
                raw_traces[drv] = df

        if not raw_traces:
            return {"supported": False, "reason": "No telemetry samples for selected laps", "series": {}}

        grid = np.linspace(0.0, max_dist, points)
        ref_drv = drivers[0] if drivers[0] in raw_traces else next(iter(raw_traces.keys()))
        ref_df = raw_traces[ref_drv]
        ref_time_grid = np.interp(grid, ref_df["lap_dist_m"].to_numpy(), ref_df["rel_time_s"].to_numpy())

        for drv, df in raw_traces.items():
            d_arr = df["lap_dist_m"].to_numpy()
            t_grid = np.interp(grid, d_arr, df["rel_time_s"].to_numpy())
            spd_grid = np.interp(grid, d_arr, np.nan_to_num(df["speed_kmh"].to_numpy(), nan=0.0))
            thr_grid = np.interp(grid, d_arr, np.nan_to_num(df["throttle_pct"].to_numpy(), nan=0.0))
            brk_grid = np.interp(grid, d_arr, df["brake"].to_numpy(dtype=float))
            gear_grid = np.round(np.interp(grid, d_arr, df["gear"].to_numpy(dtype=float)))
            rpm_grid = np.interp(grid, d_arr, np.nan_to_num(df["rpm"].to_numpy(), nan=0.0))
            delta_s = t_grid - ref_time_grid

            series[drv] = {
                "lap_number": chosen_laps[drv],
                "distance_m": [round(float(v), 1) for v in grid],
                "speed_kmh": [round(float(v), 1) for v in spd_grid],
                "throttle_pct": [round(float(v), 1) for v in thr_grid],
                "brake": [int(v >= 0.5) for v in brk_grid],
                "gear": [int(v) for v in gear_grid],
                "rpm": [round(float(v), 0) for v in rpm_grid],
                "delta_to_ref_s": [round(float(v), 3) for v in delta_s],
                "rel_time_s": [round(float(v), 3) for v in t_grid],
            }

        # Fetch circuit corners for overlay annotations
        race = self.duck.query(
            "SELECT circuit_id FROM races WHERE season=? AND round_number=?", [season, round_number]
        )
        circuit = self.sqlite.get_circuit(race[0]["circuit_id"]) if race else None

        return {
            "supported": True,
            "season": season,
            "round_number": round_number,
            "session_code": session_code,
            "reference_driver": ref_drv,
            "corners": circuit.get("corners", []) if circuit else [],
            "series": series,
        }
