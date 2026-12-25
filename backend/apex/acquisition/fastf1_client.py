from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import fastf1
import numpy as np
import pandas as pd

from apex.config import settings
from apex.processing.canonical import (
    normalize_circuit_id,
    normalize_constructor_id,
    normalize_grid_position,
    normalize_result_position,
)

logger = logging.getLogger(__name__)


def _td_to_ms(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timedelta):
        return round(val.total_seconds() * 1000.0, 3)
    try:
        return round(pd.to_timedelta(val).total_seconds() * 1000.0, 3)
    except Exception:
        return None


def _td_to_s(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timedelta):
        return round(val.total_seconds(), 4)
    try:
        return round(pd.to_timedelta(val).total_seconds(), 4)
    except Exception:
        return None


def _slugify(text: str) -> str:
    return (
        text.lower()
        .replace(" ", "_")
        .replace("-", "_")
        .replace("'", "")
        .replace(".", "")
    )


class FastF1Client:
    """Wrapper around FastF1 3.x with local disk cache and normalized dataframe extraction."""

    def __init__(self) -> None:
        settings.fastf1_cache_dir.mkdir(parents=True, exist_ok=True)
        fastf1.Cache.enable_cache(str(settings.fastf1_cache_dir))

    def get_schedule(self, season: int) -> pd.DataFrame:
        return fastf1.get_event_schedule(season, include_testing=False)

    def load_session(
        self,
        season: int,
        round_number: int,
        session_code: str = "R",
        load_telemetry: bool = True,
    ) -> fastf1.core.Session:
        import os, sys

        session = fastf1.get_session(season, round_number, session_code)
        # Never block background workers waiting for interactive F1 login prompts
        orig_stdin = sys.stdin
        try:
            if not os.environ.get("F1_USERNAME") and sys.stdin is not None:
                sys.stdin = open(os.devnull, "r", encoding="utf-8")
            session.load(
                laps=True,
                telemetry=load_telemetry,
                weather=True,
                messages=True,
            )
        finally:
            if sys.stdin is not orig_stdin:
                try:
                    sys.stdin.close()
                except Exception:
                    pass
                sys.stdin = orig_stdin
        return session

    def extract_session_bundle(
        self,
        session: fastf1.core.Session,
        season: int,
        round_number: int,
        session_code: str,
        circuit_id: str,
        load_telemetry: bool = True,
    ) -> Dict[str, Any]:
        results_df = self._extract_results(session, season, round_number, session_code)
        laps_df = self._extract_laps(session, season, round_number, session_code, results_df)
        rc_df = self._extract_race_control(session, season, round_number, session_code)
        weather_df = self._extract_weather(session, season, round_number, session_code)
        telemetry_meta: Dict[str, Any] = {
            "expected_drivers": 0,
            "covered_drivers": 0,
            "failed_drivers": 0,
            "driver_errors": {},
        }
        if load_telemetry:
            telemetry_df = self._extract_telemetry(session, season, round_number, session_code)
            telemetry_meta = dict(getattr(self, "last_telemetry_meta", telemetry_meta))
        else:
            telemetry_df = pd.DataFrame()
        circuit_bundle = self._extract_circuit_geometry(session, season, normalize_circuit_id(circuit_id), laps_df)

        return {
            "results": results_df,
            "laps": laps_df,
            "race_control": rc_df,
            "weather": weather_df,
            "telemetry": telemetry_df,
            "telemetry_meta": telemetry_meta,
            "circuit": circuit_bundle,
        }

    def _extract_results(
        self, session: fastf1.core.Session, season: int, round_number: int, session_code: str
    ) -> pd.DataFrame:
        res = session.results
        if res is None or res.empty:
            return pd.DataFrame()
        rows: List[Dict[str, Any]] = []
        for _, r in res.iterrows():
            abbr = str(r.get("Abbreviation") or "").strip()
            if not abbr:
                continue
            drv_num = r.get("DriverNumber")
            try:
                drv_num_int = int(drv_num) if pd.notna(drv_num) else None
            except Exception:
                drv_num_int = None
            team_name = str(r.get("TeamName") or "Unknown")
            status_val = str(r.get("Status") or "Unknown")
            raw_grid = int(r["GridPosition"]) if pd.notna(r.get("GridPosition")) else None
            raw_pos = int(r["Position"]) if pd.notna(r.get("Position")) else None
            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": session_code,
                    "driver_code": abbr,
                    "driver_number": drv_num_int,
                    "driver_name": str(r.get("FullName") or abbr),
                    "constructor_id": normalize_constructor_id(team_name, season=season),
                    "constructor_name": team_name,
                    "grid_position": normalize_grid_position(raw_grid),
                    "position": normalize_result_position(raw_pos, status=status_val),
                    "status": status_val,
                    "points": float(r["Points"]) if pd.notna(r.get("Points")) else 0.0,
                    "laps_completed": int(r["Laps"]) if pd.notna(r.get("Laps")) else None,
                    "time_text": str(r.get("Time")) if pd.notna(r.get("Time")) else None,
                    "q1_ms": _td_to_ms(r.get("Q1")),
                    "q2_ms": _td_to_ms(r.get("Q2")),
                    "q3_ms": _td_to_ms(r.get("Q3")),
                    "fastest_lap_rank": None,
                    "source": "fastf1",
                }
            )
        return pd.DataFrame(rows)

    def _extract_laps(
        self,
        session: fastf1.core.Session,
        season: int,
        round_number: int,
        session_code: str,
        results_df: pd.DataFrame,
    ) -> pd.DataFrame:
        laps = session.laps
        if laps is None or laps.empty:
            return pd.DataFrame()

        team_map: Dict[str, str] = {}
        if not results_df.empty:
            team_map = dict(zip(results_df["driver_code"], results_df["constructor_id"]))

        df = laps.copy()
        df["lap_end_s"] = df["Time"].apply(_td_to_s)
        df["lap_start_s"] = df["LapStartTime"].apply(_td_to_s)
        df["pit_in_s"] = df["PitInTime"].apply(_td_to_s)
        df["pit_out_s"] = df["PitOutTime"].apply(_td_to_s)

        # Compute gap to leader and interval at lap completion where Time & Position exist
        leader_times = (
            df[df["Position"] == 1]
            .dropna(subset=["lap_end_s"])
            .groupby("LapNumber")["lap_end_s"]
            .min()
            .to_dict()
        )
        # Sort by LapNumber, Position to compute interval to car ahead
        df = df.sort_values(["LapNumber", "Position", "lap_end_s"], na_position="last")
        prev_time_by_lap: Dict[int, float] = {}
        gaps: List[Optional[float]] = []
        intervals: List[Optional[float]] = []

        for _, row in df.iterrows():
            ln = int(row["LapNumber"]) if pd.notna(row.get("LapNumber")) else 0
            t_end = row["lap_end_s"]
            if t_end is None or pd.isna(t_end):
                gaps.append(None)
                intervals.append(None)
                continue
            lead_t = leader_times.get(ln)
            gaps.append(round(float(t_end - lead_t), 3) if lead_t is not None else None)
            prev_t = prev_time_by_lap.get(ln)
            intervals.append(round(float(t_end - prev_t), 3) if prev_t is not None else 0.0)
            prev_time_by_lap[ln] = float(t_end)

        df["gap_to_leader_s"] = gaps
        df["interval_s"] = intervals

        # Compute pit durations by pairing PitInTime of lap k with PitOutTime of lap k+1
        pit_in_lookup: Dict[Tuple[str, int], float] = {}
        for _, row in df.iterrows():
            if pd.notna(row.get("pit_in_s")) and pd.notna(row.get("LapNumber")):
                pit_in_lookup[(str(row["Driver"]), int(row["LapNumber"]))] = float(row["pit_in_s"])

        rows: List[Dict[str, Any]] = []
        for _, r in df.iterrows():
            drv = str(r.get("Driver") or "").strip()
            if not drv:
                continue
            ln = int(r["LapNumber"]) if pd.notna(r.get("LapNumber")) else 0
            try:
                drv_num = int(r["DriverNumber"]) if pd.notna(r.get("DriverNumber")) else None
            except Exception:
                drv_num = None
            team = team_map.get(drv) or normalize_constructor_id(str(r.get("Team") or "unknown"), season=season)
            is_pit_in = pd.notna(r.get("PitInTime"))
            is_pit_out = pd.notna(r.get("PitOutTime"))
            pit_dur_ms = None
            is_red_flag_pit = False
            if is_pit_out and (drv, ln - 1) in pit_in_lookup and pd.notna(r.get("pit_out_s")):
                dur_s = float(r["pit_out_s"]) - pit_in_lookup[(drv, ln - 1)]
                # Retain red-flag pit durations (>200s) instead of dropping them; downstream flags non-comparable
                if dur_s > 5.0:
                    pit_dur_ms = round(dur_s * 1000.0, 1)
                    is_red_flag_pit = dur_s > 200.0

            raw_ts = r.get("TrackStatus")
            track_status = str(raw_ts).strip() if pd.notna(raw_ts) and str(raw_ts).strip() and str(raw_ts).strip().lower() != "nan" else "1"
            is_accurate = bool(r.get("IsAccurate")) if pd.notna(r.get("IsAccurate")) else False
            if is_red_flag_pit:
                is_accurate = False

            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": session_code,
                    "driver_code": drv,
                    "driver_number": drv_num,
                    "constructor_id": team,
                    "lap_number": ln,
                    "position": int(r["Position"]) if pd.notna(r.get("Position")) else None,
                    "lap_time_ms": _td_to_ms(r.get("LapTime")),
                    "sector1_ms": _td_to_ms(r.get("Sector1Time")),
                    "sector2_ms": _td_to_ms(r.get("Sector2Time")),
                    "sector3_ms": _td_to_ms(r.get("Sector3Time")),
                    "compound": str(r["Compound"]).upper() if pd.notna(r.get("Compound")) else None,
                    "tyre_life": int(r["TyreLife"]) if pd.notna(r.get("TyreLife")) else None,
                    "stint": int(r["Stint"]) if pd.notna(r.get("Stint")) else None,
                    "is_pit_out_lap": bool(is_pit_out),
                    "is_pit_in_lap": bool(is_pit_in),
                    "pit_duration_ms": pit_dur_ms,
                    "track_status": track_status,
                    "is_accurate": is_accurate,
                    "speed_i1": float(r["SpeedI1"]) if pd.notna(r.get("SpeedI1")) else None,
                    "speed_i2": float(r["SpeedI2"]) if pd.notna(r.get("SpeedI2")) else None,
                    "speed_fl": float(r["SpeedFL"]) if pd.notna(r.get("SpeedFL")) else None,
                    "speed_st": float(r["SpeedST"]) if pd.notna(r.get("SpeedST")) else None,
                    "lap_start_time_s": r["lap_start_s"],
                    "gap_to_leader_s": r["gap_to_leader_s"] if pd.notna(r["gap_to_leader_s"]) else None,
                    "interval_s": r["interval_s"] if pd.notna(r["interval_s"]) else None,
                    "source": "fastf1",
                }
            )
        return pd.DataFrame(rows)

    def _extract_race_control(
        self, session: fastf1.core.Session, season: int, round_number: int, session_code: str
    ) -> pd.DataFrame:
        rc = getattr(session, "race_control_messages", None)
        if rc is None or rc.empty:
            return pd.DataFrame()
        rows: List[Dict[str, Any]] = []
        try:
            t0 = session.t0_date
        except Exception:
            info = getattr(session, "session_info", None) or {}
            t0 = info.get("StartDate") or (rc["Time"].dropna().min() if "Time" in rc.columns and not rc["Time"].dropna().empty else None)
        for _, r in rc.iterrows():
            utc_ts = r.get("Time")
            event_time_s = None
            if pd.notna(utc_ts) and t0 is not None:
                try:
                    event_time_s = round((pd.to_datetime(utc_ts) - pd.to_datetime(t0)).total_seconds(), 3)
                except Exception:
                    event_time_s = None
            rn = r.get("RacingNumber")
            try:
                drv_num = int(rn) if pd.notna(rn) and str(rn).isdigit() else None
            except Exception:
                drv_num = None
            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": session_code,
                    "event_time_s": event_time_s,
                    "utc_time": str(utc_ts) if pd.notna(utc_ts) else None,
                    "lap_number": int(r["Lap"]) if pd.notna(r.get("Lap")) else None,
                    "category": str(r.get("Category") or "Other"),
                    "flag": str(r.get("Flag")) if pd.notna(r.get("Flag")) else None,
                    "scope": str(r.get("Scope")) if pd.notna(r.get("Scope")) else None,
                    "sector": int(r["Sector"]) if pd.notna(r.get("Sector")) else None,
                    "driver_number": drv_num,
                    "message": str(r.get("Message") or ""),
                    "source": "fastf1",
                }
            )
        return pd.DataFrame(rows)

    def _extract_weather(
        self, session: fastf1.core.Session, season: int, round_number: int, session_code: str
    ) -> pd.DataFrame:
        w = getattr(session, "weather_data", None)
        if w is None or w.empty:
            return pd.DataFrame()
        rows: List[Dict[str, Any]] = []
        for _, r in w.iterrows():
            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": session_code,
                    "event_time_s": _td_to_s(r.get("Time")),
                    "air_temp_c": float(r["AirTemp"]) if pd.notna(r.get("AirTemp")) else None,
                    "track_temp_c": float(r["TrackTemp"]) if pd.notna(r.get("TrackTemp")) else None,
                    "humidity_pct": float(r["Humidity"]) if pd.notna(r.get("Humidity")) else None,
                    "pressure_mbar": float(r["Pressure"]) if pd.notna(r.get("Pressure")) else None,
                    "rainfall": bool(r["Rainfall"]) if pd.notna(r.get("Rainfall")) else False,
                    "wind_direction_deg": float(r["WindDirection"]) if pd.notna(r.get("WindDirection")) else None,
                    "wind_speed_ms": float(r["WindSpeed"]) if pd.notna(r.get("WindSpeed")) else None,
                    "source": "fastf1",
                }
            )
        return pd.DataFrame(rows)

    def _extract_telemetry(
        self, session: fastf1.core.Session, season: int, round_number: int, session_code: str
    ) -> pd.DataFrame:
        laps = getattr(session, "laps", None)
        if laps is None or laps.empty:
            return pd.DataFrame()
        try:
            car_data = getattr(session, "car_data", None)
        except Exception:
            car_data = None
        if not car_data:
            return pd.DataFrame()

        frames: List[pd.DataFrame] = []
        driver_errors: Dict[str, str] = {}
        drivers = laps["Driver"].dropna().unique().tolist()
        for drv in drivers:
            try:
                dlaps = laps.pick_drivers(drv)
                if dlaps.empty:
                    driver_errors[str(drv)] = "no_laps"
                    continue
                drv_num = str(dlaps["DriverNumber"].iloc[0])
                tel = dlaps.get_telemetry(frequency="original")
                if tel is None or tel.empty:
                    driver_errors[str(drv)] = "empty_telemetry"
                    continue
                tel = tel.reset_index(drop=True)

                # Map each telemetry timestamp to its lap number using lap start/end boundaries;
                # leave pre-race and post-race samples as NA/None instead of clipping to lap 1 / last lap.
                dlaps_sorted = dlaps.dropna(subset=["LapStartTime"]).sort_values("LapStartTime")
                lap_starts_s = dlaps_sorted["LapStartTime"].dt.total_seconds().to_numpy(dtype=np.float64)
                lap_nums = dlaps_sorted["LapNumber"].to_numpy(dtype=np.int32)
                tel_t = tel["SessionTime"].dt.total_seconds().to_numpy(dtype=np.float64)
                if len(lap_nums) > 0:
                    idx = np.searchsorted(lap_starts_s, tel_t, side="right") - 1
                    safe_idx = np.clip(idx, 0, len(lap_nums) - 1)
                    assigned_arr = pd.array(lap_nums[safe_idx], dtype="Int32")
                    before_race = tel_t < lap_starts_s[0]
                    if "Time" in dlaps_sorted.columns and dlaps_sorted["Time"].notna().any():
                        last_end_s = float(dlaps_sorted["Time"].dropna().dt.total_seconds().max())
                        after_race = tel_t > last_end_s
                    else:
                        after_race = np.zeros(len(tel), dtype=bool)
                    out_of_bounds = before_race | after_race | (~np.isfinite(tel_t))
                    assigned_laps = pd.Series(assigned_arr, dtype="Int32")
                    assigned_laps.iloc[out_of_bounds] = pd.NA
                else:
                    assigned_laps = pd.Series([pd.NA] * len(tel), dtype="Int32")

                sub = pd.DataFrame(
                    {
                        "season": np.int32(season),
                        "round_number": np.int32(round_number),
                        "session_code": session_code,
                        "driver_code": drv,
                        "driver_number": np.int32(int(drv_num)) if drv_num.isdigit() else np.int32(0),
                        "lap_number": assigned_laps,
                        "session_time_s": np.round(tel_t, 3),
                        "distance_m": np.round(tel["Distance"].to_numpy(dtype=np.float64), 2)
                        if "Distance" in tel.columns
                        else np.nan,
                        "relative_distance": np.round(tel["RelativeDistance"].to_numpy(dtype=np.float64), 5)
                        if "RelativeDistance" in tel.columns
                        else np.nan,
                        "speed_kmh": np.round(tel["Speed"].to_numpy(dtype=np.float32), 1)
                        if "Speed" in tel.columns
                        else np.nan,
                        "throttle_pct": np.round(tel["Throttle"].to_numpy(dtype=np.float32), 1)
                        if "Throttle" in tel.columns
                        else np.nan,
                        "brake": tel["Brake"].astype("boolean") if "Brake" in tel.columns else pd.Series(pd.NA, index=range(len(tel)), dtype="boolean"),
                        "gear": pd.to_numeric(tel["nGear"], errors="coerce").astype("Int16") if "nGear" in tel.columns else pd.Series(pd.NA, index=range(len(tel)), dtype="Int16"),
                        "rpm": pd.to_numeric(tel["RPM"], errors="coerce").to_numpy(dtype=np.float32) if "RPM" in tel.columns else np.nan,
                        "drs": pd.to_numeric(tel["DRS"], errors="coerce").astype("Int16") if "DRS" in tel.columns else pd.Series(pd.NA, index=range(len(tel)), dtype="Int16"),
                        "x": np.round(tel["X"].to_numpy(dtype=np.float32), 1) if "X" in tel.columns else np.nan,
                        "y": np.round(tel["Y"].to_numpy(dtype=np.float32), 1) if "Y" in tel.columns else np.nan,
                        "z": np.round(tel["Z"].to_numpy(dtype=np.float32), 1) if "Z" in tel.columns else np.nan,
                        "driver_ahead": tel["DriverAhead"].astype(str).to_numpy()
                        if "DriverAhead" in tel.columns
                        else "",
                        "distance_ahead_m": np.round(
                            pd.to_numeric(tel["DistanceToDriverAhead"], errors="coerce").to_numpy(dtype=np.float32), 2
                        )
                        if "DistanceToDriverAhead" in tel.columns
                        else np.nan,
                        "provenance_source": tel["Source"].astype(str).to_numpy()
                        if "Source" in tel.columns
                        else "unknown",
                    }
                )
                frames.append(sub)
            except Exception as exc:
                logger.warning("Telemetry extraction failed for %s: %s", drv, exc)
                driver_errors[str(drv)] = str(exc)[:200]
                continue

        self.last_telemetry_meta = {
            "expected_drivers": len(drivers),
            "covered_drivers": len(frames),
            "failed_drivers": len(driver_errors),
            "driver_errors": driver_errors,
        }
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def _extract_circuit_geometry(
        self,
        session: fastf1.core.Session,
        season: int,
        circuit_id: str,
        laps_df: pd.DataFrame,
    ) -> Optional[Dict[str, Any]]:
        try:
            ci = session.get_circuit_info()
        except Exception as exc:
            logger.warning("No circuit info for %s: %s", circuit_id, exc)
            ci = None

        geometry_pts: List[Dict[str, float]] = []
        length_m: Optional[float] = None
        sectors_bounds: List[Dict[str, Any]] = []

        # Reference lap racing line from fastest accurate lap
        try:
            fastest = session.laps.pick_fastest()
            if fastest is not None and not fastest.empty:
                tel = fastest.get_telemetry()
                if tel is not None and not tel.empty and "X" in tel.columns and "Y" in tel.columns:
                    # Resample to ~220 ordered points along track distance for crisp map rendering
                    valid = tel.dropna(subset=["X", "Y", "Distance"]).copy()
                    if not valid.empty:
                        length_m = round(float(valid["Distance"].max()), 1)
                        step = max(1, len(valid) // 240)
                        sampled = valid.iloc[::step]
                        for _, p in sampled.iterrows():
                            geometry_pts.append(
                                {
                                    "x": round(float(p["X"]), 1),
                                    "y": round(float(p["Y"]), 1),
                                    "d": round(float(p["Distance"]), 1),
                                    "speed": round(float(p["Speed"]), 1) if pd.notna(p.get("Speed")) else 0.0,
                                }
                            )
                        # Sector distance estimates from fastest lap sector times
                        s1 = _td_to_ms(fastest.get("Sector1Time"))
                        s2 = _td_to_ms(fastest.get("Sector2Time"))
                        s3 = _td_to_ms(fastest.get("Sector3Time"))
                        if s1 and s2 and s3 and length_m:
                            t1 = s1 / 1000.0
                            t2 = (s1 + s2) / 1000.0
                            t_rel = (valid["Time"] - valid["Time"].iloc[0]).dt.total_seconds()
                            d_s1 = float(valid.loc[(t_rel - t1).abs().idxmin(), "Distance"])
                            d_s2 = float(valid.loc[(t_rel - t2).abs().idxmin(), "Distance"])
                            sectors_bounds = [
                                {"sector": 1, "start_m": 0.0, "end_m": round(d_s1, 1)},
                                {"sector": 2, "start_m": round(d_s1, 1), "end_m": round(d_s2, 1)},
                                {"sector": 3, "start_m": round(d_s2, 1), "end_m": length_m},
                            ]
        except Exception as exc:
            logger.warning("Reference lap geometry extraction failed: %s", exc)

        corners: List[Dict[str, Any]] = []
        rotation_deg = 0.0
        if ci is not None:
            rotation_deg = float(getattr(ci, "rotation", 0.0) or 0.0)
            if getattr(ci, "corners", None) is not None and not ci.corners.empty:
                for _, c in ci.corners.iterrows():
                    corners.append(
                        {
                            "number": int(c["Number"]),
                            "letter": str(c.get("Letter") or ""),
                            "x": round(float(c["X"]), 1),
                            "y": round(float(c["Y"]), 1),
                            "distance_m": round(float(c["Distance"]), 1),
                            "angle_deg": round(float(c["Angle"]), 1) if pd.notna(c.get("Angle")) else 0.0,
                        }
                    )

        if not corners and not geometry_pts:
            return None

        ev = session.event
        return {
            "circuit_id": circuit_id,
            "layout_version": f"{season}.v1",
            "season_from": season,
            "season_to": season,
            "circuit_name": str(ev.get("Location") or ev.get("EventName") or circuit_id),
            "country": str(ev.get("Country") or ""),
            "locality": str(ev.get("Location") or ""),
            "length_m": length_m,
            "rotation_deg": rotation_deg,
            "source": "fastf1_sampled_racing_line",
            "registration_uncertainty_m": 12.0,
            "overtaking_assistance_type": "ACTIVE_AERO_MOM" if season >= 2026 else "DRS",
            "geometry": geometry_pts,
            "corners": corners,
            "sectors": sectors_bounds,
            "pit_lane": [],
            "drs_zones": [],
        }
