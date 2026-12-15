from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


class RaceReconstructionEngine:
    """Reconstructs synchronised full-race states and replay keyframes with explicit provenance."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def get_race_timeline_summary(self, season: int, round_number: int, session_code: str = "R") -> Dict[str, Any]:
        races = self.duck.query(
            "SELECT * FROM races WHERE season=? AND round_number=?", [season, round_number]
        )
        race_info = races[0] if races else None
        laps_stats = self.duck.query(
            """
            SELECT MIN(lap_start_time_s) AS min_t,
                   MAX(lap_start_time_s + COALESCE(lap_time_ms, 90000)/1000.0) AS max_t,
                   MAX(lap_number) AS max_lap,
                   COUNT(*) AS total_lap_records
            FROM laps
            WHERE season=? AND round_number=? AND session_code=?
            """,
            [season, round_number, session_code],
        )
        ls = laps_stats[0] if laps_stats else {}
        rc = self.duck.query(
            """
            SELECT event_time_s, lap_number, category, flag, scope, message
            FROM race_control
            WHERE season=? AND round_number=? AND session_code=?
            ORDER BY event_time_s NULLS LAST, lap_number NULLS LAST
            """,
            [season, round_number, session_code],
        )
        overtakes = self.duck.query(
            """
            SELECT overtake_id, lap_number, event_time_s, attacker, defender, new_position,
                   completion_corner, origin_corner, is_genuine_on_track, event_class, confidence
            FROM overtakes
            WHERE season=? AND round_number=?
            ORDER BY event_time_s NULLS LAST, lap_number
            """,
            [season, round_number],
        )
        incidents = self.duck.query(
            """
            SELECT incident_id, lap_number, event_time_s, driver_code, incident_type,
                   corner_number, severity, triggered_sc, triggered_vsc, triggered_red_flag, evidence_text
            FROM incidents
            WHERE season=? AND round_number=?
            ORDER BY event_time_s NULLS LAST, lap_number
            """,
            [season, round_number],
        )
        has_tel = self.duck.telemetry_path(season, round_number, session_code).exists()
        circuit = self.sqlite.get_circuit(race_info["circuit_id"]) if race_info else None
        return {
            "race": race_info,
            "circuit": circuit,
            "has_telemetry": has_tel,
            "min_time_s": round(float(ls["min_t"]), 1) if ls.get("min_t") is not None else 0.0,
            "max_time_s": round(float(ls["max_t"]), 1) if ls.get("max_t") is not None else 5400.0,
            "max_lap": int(ls["max_lap"]) if ls.get("max_lap") else 0,
            "race_control": rc,
            "overtakes": overtakes,
            "incidents": incidents,
        }

    def get_snapshot_at_time(
        self, season: int, round_number: int, t_s: float, session_code: str = "R"
    ) -> Dict[str, Any]:
        """Reconstructs exact multi-driver race state at arbitrary timestamp t_s."""
        # Find active lap row for each driver at t_s
        laps_df = self.duck.query_df(
            """
            SELECT driver_code, driver_number, constructor_id, lap_number, position,
                   lap_time_ms, compound, tyre_life, stint, is_pit_in_lap, is_pit_out_lap,
                   track_status, lap_start_time_s, gap_to_leader_s, interval_s
            FROM laps
            WHERE season=? AND round_number=? AND session_code=?
              AND lap_start_time_s IS NOT NULL
              AND lap_start_time_s <= ?
            ORDER BY driver_code, lap_start_time_s DESC
            """,
            [season, round_number, session_code, t_s],
        )
        latest_laps = laps_df.drop_duplicates(subset=["driver_code"], keep="first") if not laps_df.empty else pd.DataFrame()

        # Query telemetry window [t_s - 2.5, t_s + 2.5]
        tel_df = self.duck.query_telemetry_parquet(
            season,
            round_number,
            session_code,
            sql_where="session_time_s BETWEEN ? AND ?",
            params=[t_s - 2.5, t_s + 2.5],
        )

        # Weather nearest to t_s
        w_rows = self.duck.query(
            """
            SELECT * FROM weather
            WHERE season=? AND round_number=? AND session_code=? AND event_time_s <= ?
            ORDER BY event_time_s DESC LIMIT 1
            """,
            [season, round_number, session_code, t_s],
        )

        # Active race control flag
        rc_rows = self.duck.query(
            """
            SELECT event_time_s, category, flag, scope, message
            FROM race_control
            WHERE season=? AND round_number=? AND session_code=?
              AND event_time_s IS NOT NULL AND event_time_s <= ?
            ORDER BY event_time_s DESC LIMIT 5
            """,
            [season, round_number, session_code, t_s],
        )

        drivers_state: List[Dict[str, Any]] = []
        if not latest_laps.empty:
            for _, lr in latest_laps.iterrows():
                drv = str(lr["driver_code"])
                # Detect retirement if lap started > 220s ago and no newer lap
                lap_age_s = t_s - float(lr["lap_start_time_s"])
                is_active = lap_age_s < 240.0

                x_val = y_val = speed_val = throttle_val = None
                gear_val = None
                brake_val = None
                prov = "unavailable"

                if not tel_df.empty and is_active:
                    dtel = tel_df[tel_df["driver_code"] == drv].sort_values("session_time_s")
                    if not dtel.empty:
                        diffs = np.abs(dtel["session_time_s"].to_numpy() - t_s)
                        min_idx = int(np.argmin(diffs))
                        min_diff = float(diffs[min_idx])
                        if min_diff <= 0.65:
                            row = dtel.iloc[min_idx]
                            x_val = float(row["x"]) if pd.notna(row["x"]) else None
                            y_val = float(row["y"]) if pd.notna(row["y"]) else None
                            speed_val = float(row["speed_kmh"]) if pd.notna(row["speed_kmh"]) else None
                            throttle_val = float(row["throttle_pct"]) if pd.notna(row["throttle_pct"]) else None
                            gear_val = int(row["gear"]) if pd.notna(row["gear"]) else None
                            brake_val = bool(row["brake"]) if pd.notna(row["brake"]) else None
                            prov = "observed" if str(row["provenance_source"]) != "interpolation" else "interpolated"
                        else:
                            # Interpolate strictly between bracketing samples within 2.5s
                            before = dtel[dtel["session_time_s"] <= t_s]
                            after = dtel[dtel["session_time_s"] > t_s]
                            if not before.empty and not after.empty:
                                b = before.iloc[-1]
                                a = after.iloc[0]
                                span = float(a["session_time_s"] - b["session_time_s"])
                                if 0.0 < span <= 2.5:
                                    w = (t_s - float(b["session_time_s"])) / span
                                    if pd.notna(b["x"]) and pd.notna(a["x"]):
                                        x_val = round(float(b["x"]) * (1 - w) + float(a["x"]) * w, 1)
                                        y_val = round(float(b["y"]) * (1 - w) + float(a["y"]) * w, 1)
                                    if pd.notna(b["speed_kmh"]) and pd.notna(a["speed_kmh"]):
                                        speed_val = round(float(b["speed_kmh"]) * (1 - w) + float(a["speed_kmh"]) * w, 1)
                                    prov = "interpolated"

                drivers_state.append(
                    {
                        "driver_code": drv,
                        "driver_number": int(lr["driver_number"]) if pd.notna(lr["driver_number"]) else None,
                        "constructor_id": str(lr["constructor_id"]),
                        "lap_number": int(lr["lap_number"]),
                        "position": int(lr["position"]) if pd.notna(lr["position"]) else None,
                        "compound": str(lr["compound"]) if pd.notna(lr["compound"]) else "UNKNOWN",
                        "tyre_life": int(lr["tyre_life"]) if pd.notna(lr["tyre_life"]) else None,
                        "stint": int(lr["stint"]) if pd.notna(lr["stint"]) else None,
                        "in_pit": bool(lr["is_pit_in_lap"] or lr["is_pit_out_lap"]),
                        "gap_to_leader_s": float(lr["gap_to_leader_s"]) if pd.notna(lr["gap_to_leader_s"]) else None,
                        "interval_s": float(lr["interval_s"]) if pd.notna(lr["interval_s"]) else None,
                        "x": x_val,
                        "y": y_val,
                        "speed_kmh": speed_val,
                        "throttle_pct": throttle_val,
                        "brake": brake_val,
                        "gear": gear_val,
                        "is_active": is_active,
                        "provenance": prov,
                    }
                )

        drivers_state.sort(key=lambda d: (d["position"] is None, d["position"] or 999))
        return {
            "timestamp_s": round(t_s, 2),
            "drivers": drivers_state,
            "weather": w_rows[0] if w_rows else None,
            "recent_race_control": rc_rows,
        }

    def get_replay_keyframes(
        self,
        season: int,
        round_number: int,
        start_s: float,
        end_s: float,
        step_s: float = 1.0,
        session_code: str = "R",
    ) -> Dict[str, Any]:
        """Returns windowed, downsampled replay frames for smooth frontend playback without full DB transfer."""
        end_s = min(end_s, start_s + 600.0)  # Cap single chunk to 10 minutes of race time
        step_s = max(0.25, min(5.0, step_s))

        tel_df = self.duck.query_telemetry_parquet(
            season,
            round_number,
            session_code,
            sql_where="session_time_s BETWEEN ? AND ?",
            params=[start_s - 1.0, end_s + 1.0],
        )
        laps_df = self.duck.query_df(
            """
            SELECT driver_code, constructor_id, lap_number, position, compound, tyre_life,
                   lap_start_time_s, gap_to_leader_s, interval_s, is_pit_in_lap, is_pit_out_lap
            FROM laps
            WHERE season=? AND round_number=? AND session_code=?
              AND lap_start_time_s IS NOT NULL
              AND lap_start_time_s <= ?
            ORDER BY driver_code, lap_start_time_s
            """,
            [season, round_number, session_code, end_s],
        )

        timestamps = np.arange(start_s, end_s + 1e-6, step_s)
        frames: List[Dict[str, Any]] = []

        if tel_df.empty and laps_df.empty:
            return {"start_s": start_s, "end_s": end_s, "step_s": step_s, "frames": []}

        # Pre-group telemetry per driver for vectorized numpy interpolation
        driver_tel: Dict[str, pd.DataFrame] = {}
        if not tel_df.empty:
            for drv, grp in tel_df.groupby("driver_code"):
                driver_tel[str(drv)] = grp.sort_values("session_time_s")

        drivers_list = sorted(set(laps_df["driver_code"].unique()).union(driver_tel.keys()))
        interp_cache: Dict[str, Dict[str, np.ndarray]] = {}
        for drv in drivers_list:
            g = driver_tel.get(drv)
            if g is None or g.empty:
                continue
            t_arr = g["session_time_s"].to_numpy(dtype=np.float64)
            x_arr = g["x"].to_numpy(dtype=np.float64)
            y_arr = g["y"].to_numpy(dtype=np.float64)
            spd_arr = g["speed_kmh"].to_numpy(dtype=np.float64)
            valid = ~np.isnan(x_arr) & ~np.isnan(y_arr)
            if valid.sum() < 2:
                continue
            t_v, x_v, y_v, s_v = t_arr[valid], x_arr[valid], y_arr[valid], spd_arr[valid]
            idx_right = np.searchsorted(t_v, timestamps)
            idx_left = np.clip(idx_right - 1, 0, len(t_v) - 1)
            idx_r_c = np.clip(idx_right, 0, len(t_v) - 1)
            gap = np.minimum(np.abs(timestamps - t_v[idx_left]), np.abs(t_v[idx_r_c] - timestamps))
            in_bounds = (timestamps >= t_v[0]) & (timestamps <= t_v[-1]) & ((t_v[idx_r_c] - t_v[idx_left]) <= 2.5)
            xi = np.interp(timestamps, t_v, x_v, left=np.nan, right=np.nan)
            yi = np.interp(timestamps, t_v, y_v, left=np.nan, right=np.nan)

            # Never replace missing speed with 0.0; interpolate ONLY across finite speed samples within 2.5s gaps
            s_ok = np.isfinite(s_v) & np.isfinite(t_v)
            if s_ok.sum() >= 2:
                ts_v, ss_v = t_v[s_ok], s_v[s_ok]
                ir_s = np.searchsorted(ts_v, timestamps)
                il_s = np.clip(ir_s - 1, 0, len(ts_v) - 1)
                irc_s = np.clip(ir_s, 0, len(ts_v) - 1)
                sgap = np.minimum(np.abs(timestamps - ts_v[il_s]), np.abs(ts_v[irc_s] - timestamps))
                si = np.where((timestamps >= ts_v[0]) & (timestamps <= ts_v[-1]) & ((ts_v[irc_s] - ts_v[il_s]) <= 2.5), np.interp(timestamps, ts_v, ss_v, left=np.nan, right=np.nan), np.nan)
            else:
                si = np.full(len(timestamps), np.nan)

            interp_cache[drv] = {
                "x": xi,
                "y": yi,
                "s": si,
                "ok": in_bounds,
                "obs": gap <= 1e-9,
            }

        # Pre-group laps per driver
        laps_by_drv: Dict[str, pd.DataFrame] = {
            str(d): grp.sort_values("lap_start_time_s")
            for d, grp in laps_df.groupby("driver_code")
        } if not laps_df.empty else {}

        for ti, ts in enumerate(timestamps):
            cars: List[Dict[str, Any]] = []
            for drv in drivers_list:
                lgrp = laps_by_drv.get(drv)
                pos = None
                lap_n = None
                comp = "UNKNOWN"
                tyre_age = None
                gap_l = None
                int_s = None
                con_id = "unknown"
                if lgrp is not None and not lgrp.empty:
                    sub = lgrp[lgrp["lap_start_time_s"] <= ts]
                    if not sub.empty:
                        lr = sub.iloc[-1]
                        if ts - float(lr["lap_start_time_s"]) < 240.0:
                            pos = int(lr["position"]) if pd.notna(lr["position"]) else None
                            lap_n = int(lr["lap_number"])
                            comp = str(lr["compound"]) if pd.notna(lr["compound"]) else "UNKNOWN"
                            tyre_age = int(lr["tyre_life"]) if pd.notna(lr["tyre_life"]) else None
                            gap_l = float(lr["gap_to_leader_s"]) if pd.notna(lr["gap_to_leader_s"]) else None
                            int_s = float(lr["interval_s"]) if pd.notna(lr["interval_s"]) else None
                            con_id = str(lr["constructor_id"])

                ic = interp_cache.get(drv)
                if ic is not None and ic["ok"][ti]:
                    x = round(float(ic["x"][ti]), 1) if np.isfinite(ic["x"][ti]) else None
                    y = round(float(ic["y"][ti]), 1) if np.isfinite(ic["y"][ti]) else None
                    spd = round(float(ic["s"][ti]), 1) if np.isfinite(ic["s"][ti]) else None
                    prov = "observed" if ic["obs"][ti] else "interpolated"
                else:
                    x = y = spd = None
                    prov = "unavailable"

                if pos is not None or x is not None:
                    cars.append(
                        {
                            "d": drv,
                            "c": con_id,
                            "p": pos,
                            "l": lap_n,
                            "comp": comp,
                            "age": tyre_age,
                            "gap": gap_l,
                            "int": int_s,
                            "x": x,
                            "y": y,
                            "spd": spd,
                            "prov": prov,
                        }
                    )
            cars.sort(key=lambda c: (c["p"] is None, c["p"] or 999))
            frames.append({"t": round(float(ts), 2), "cars": cars})

        return {"start_s": start_s, "end_s": end_s, "step_s": step_s, "frames": frames}
