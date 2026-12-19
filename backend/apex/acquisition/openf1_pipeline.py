from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
import pandas as pd

from apex.acquisition.manifest import AcquisitionTracker
from apex.acquisition.openf1_client import OpenF1Client
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore

logger = logging.getLogger(__name__)


def _slugify(val: str) -> str:
    return (
        val.lower()
        .strip()
        .replace(" ", "_")
        .replace("-", "_")
        .replace("'", "")
        .replace(".", "")
    )


def _parse_iso_s(ts: Optional[str], t0: pd.Timestamp) -> Optional[float]:
    if not ts:
        return None
    try:
        return round((pd.to_datetime(ts, utc=True) - t0).total_seconds(), 3)
    except Exception:
        return None


def _assign_recorded_laps(times: np.ndarray, laps: pd.DataFrame | None) -> pd.arrays.IntegerArray:
    """Retain raw samples but label only those inside a defensible lap window."""
    assigned = np.full(len(times), np.nan)
    if laps is None or laps.empty or not {"lap_number", "lap_start_time_s"} <= set(laps.columns):
        return pd.array(assigned, dtype="Int32")

    windows = laps.reindex(columns=["lap_number", "lap_start_time_s", "lap_time_ms"]).apply(
        pd.to_numeric, errors="coerce"
    )
    windows = windows[np.isfinite(windows["lap_start_time_s"]) & np.isfinite(windows["lap_number"])]
    windows = windows[windows["lap_number"].gt(0) & windows["lap_number"].mod(1).eq(0)]
    windows = windows.drop_duplicates().sort_values("lap_start_time_s")
    if windows.empty:
        return pd.array(assigned, dtype="Int32")

    ambiguous = (windows["lap_start_time_s"].duplicated(keep=False) |
                 windows["lap_number"].duplicated(keep=False)).to_numpy()
    starts = windows["lap_start_time_s"].to_numpy(dtype=float, na_value=np.nan)
    numbers = windows["lap_number"].to_numpy(dtype=float, na_value=np.nan)
    duration = windows["lap_time_ms"].to_numpy(dtype=float, na_value=np.nan) / 1000.0
    next_start = np.r_[starts[1:], np.nan]
    consecutive = np.r_[np.diff(numbers) == 1, False]
    next_unambiguous = ~np.r_[ambiguous[1:], True]
    has_duration = np.isfinite(duration) & (duration > 0)
    # A consecutive recorded start can bound a missing duration. A missing lap
    # or an ambiguous next lap is not evidence that the car kept circulating.
    ends = np.where(has_duration, starts + duration,
                    np.where(consecutive & next_unambiguous, next_start, np.nan))
    ends = np.fmin(ends, np.where(has_duration, next_start, np.nan))
    candidates = np.searchsorted(starts, times, side="right") - 1
    indexes = np.maximum(candidates, 0)
    usable = (np.isfinite(times) & (candidates >= 0) & ~ambiguous[indexes] & (times < ends[indexes]))
    assigned[usable] = numbers[indexes[usable]]
    return pd.array(assigned, dtype="Int32")


class OpenF1HistoricalPipeline:
    """Acquires 2023-2026+ historical laps, stints, intervals, race control, weather, telemetry, and MultiViewer circuit geometry."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self.tracker = AcquisitionTracker(self.sqlite, worker_id="openf1-acq-1")
        self.openf1 = OpenF1Client(timeout_s=35.0)
        self.mv_client = httpx.Client(timeout=20.0, headers={"User-Agent": "APEX-Intelligence/0.1"})

    def map_openf1_sessions(self, seasons: List[int]) -> List[Dict[str, Any]]:
        """Matches OpenF1 Race sessions (2023+) to DuckDB (season, round_number)."""
        races_df = self.duck.query_df(
            "SELECT season, round_number, race_name, circuit_id, country, locality, race_date, status FROM races WHERE status='COMPLETED'"
        )
        matched: List[Dict[str, Any]] = []
        sess_updates: List[Dict[str, Any]] = []

        for year in seasons:
            if year < 2023:
                continue
            try:
                of_sessions = self.openf1.fetch_sessions(year=year)
            except Exception as exc:
                logger.warning("Failed OpenF1 sessions for %d: %s", year, exc)
                continue

            race_sessions = [s for s in of_sessions if s.get("session_name") == "Race"]
            race_sessions.sort(key=lambda s: str(s.get("date_start") or ""))

            yr_races = races_df[races_df["season"] == year].sort_values("round_number")
            for idx, (_, r) in enumerate(yr_races.iterrows()):
                r_date = str(r["race_date"] or "")[:10]
                cand = next(
                    (s for s in race_sessions if str(s.get("date_start") or "")[:10] == r_date),
                    None,
                )
                if cand is None and idx < len(race_sessions):
                    # Fallback match by country/location
                    loc_low = str(r["locality"] or "").lower()
                    cnt_low = str(r["country"] or "").lower()
                    cand = next(
                        (
                            s
                            for s in race_sessions
                            if loc_low in str(s.get("location") or "").lower()
                            or cnt_low in str(s.get("country_name") or "").lower()
                        ),
                        None,
                    )
                if cand:
                    item = {
                        "season": int(year),
                        "round_number": int(r["round_number"]),
                        "race_name": str(r["race_name"]),
                        "circuit_id": str(r["circuit_id"]),
                        "openf1_session_key": int(cand["session_key"]),
                        "openf1_meeting_key": int(cand["meeting_key"]),
                        "circuit_key": int(cand["circuit_key"]) if cand.get("circuit_key") else None,
                        "date_start": str(cand["date_start"]),
                    }
                    matched.append(item)
                    sess_updates.append(
                        {
                            "season": int(year),
                            "round_number": int(r["round_number"]),
                            "session_code": "R",
                            "session_name": "Race",
                            "session_date_utc": str(cand["date_start"]),
                            "status": "COMPLETED",
                            "openf1_session_key": int(cand["session_key"]),
                            "openf1_meeting_key": int(cand["meeting_key"]),
                            "source": "openf1",
                        }
                    )

        if sess_updates:
            self.duck.upsert_df("sessions", pd.DataFrame(sess_updates))
        return matched

    def acquire_circuit_geometry_mv(
        self, circuit_id: str, circuit_key: int, season: int, country: str = "", locality: str = ""
    ) -> Optional[Dict[str, Any]]:
        """Fetches accurate circuit track coordinates & corner registry from MultiViewer public API."""
        existing = self.sqlite.get_circuit(circuit_id)
        if existing and len(existing.get("geometry", [])) > 100 and len(existing.get("corners", [])) > 0:
            return existing

        try:
            resp = self.mv_client.get(f"https://api.multiviewer.app/api/v1/circuits/{circuit_key}/{season}")
            if resp.status_code != 200:
                resp = self.mv_client.get(f"https://api.multiviewer.app/api/v1/circuits/{circuit_key}/2024")
            if resp.status_code != 200:
                return None
            d = resp.json()
        except Exception as exc:
            logger.warning("MultiViewer circuit %s failed: %s", circuit_key, exc)
            return None

        xs = d.get("x") or []
        ys = d.get("y") or []
        if len(xs) < 20 or len(xs) != len(ys):
            return None

        # Compute cumulative arc-length along the loop
        pts_arr = np.column_stack([np.array(xs, dtype=float), np.array(ys, dtype=float)])
        diffs = np.linalg.norm(np.diff(pts_arr, axis=0), axis=1)
        # FastF1 / MultiViewer coordinates are in 1/10 meter units
        cum_m = np.concatenate([[0.0], np.cumsum(diffs) / 10.0])
        total_len = float(cum_m[-1])

        step = max(1, len(xs) // 240)
        geom = [
            {"x": round(float(xs[i]), 1), "y": round(float(ys[i]), 1), "d": round(float(cum_m[i]), 1), "speed": 180.0}
            for i in range(0, len(xs), step)
        ]

        corners = []
        for c in d.get("corners") or []:
            tp = c.get("trackPosition") or {}
            cx = float(tp.get("x", 0.0))
            cy = float(tp.get("y", 0.0))
            # Match corner XY to cumulative distance along track
            idx = int(np.argmin(np.linalg.norm(pts_arr - np.array([cx, cy]), axis=1)))
            corners.append(
                {
                    "number": int(c["number"]),
                    "letter": str(c.get("letter") or ""),
                    "x": round(cx, 1),
                    "y": round(cy, 1),
                    "distance_m": round(float(cum_m[idx]), 1),
                    "angle_deg": round(float(c.get("angle") or 0.0), 1),
                }
            )

        circ = {
            "circuit_id": circuit_id,
            "layout_version": f"{season}.mv1",
            "season_from": season,
            "season_to": season,
            "circuit_name": str(d.get("circuitName") or circuit_id),
            "country": str(d.get("countryName") or country),
            "locality": str(d.get("location") or locality),
            "length_m": round(total_len, 1),
            "rotation_deg": float(d.get("rotation") or 0.0),
            "source": "multiviewer_f1_geometry",
            "registration_uncertainty_m": 10.0,
            "overtaking_assistance_type": "ACTIVE_AERO_MOM" if season >= 2026 else "DRS",
            "geometry": geom,
            "corners": corners,
            "sectors": [],
            "pit_lane": [],
            "drs_zones": [],
        }
        self.sqlite.upsert_circuit(circ)
        return circ

    def acquire_race(
        self,
        item: Dict[str, Any],
        include_telemetry: bool = False,
        force: bool = False,
    ) -> Dict[str, Any]:
        season = item["season"]
        rnd = item["round_number"]
        race_name = item["race_name"]
        circuit_id = item["circuit_id"]
        sk = item["openf1_session_key"]
        ck = item.get("circuit_key")

        task_key = f"openf1:{season}:{rnd:02d}:R:{'full' if include_telemetry else 'laps'}"
        if not force and self.tracker.is_completed(task_key):
            partition = self.duck.telemetry_path(season, rnd, "R") if include_telemetry else None
            if partition is None or (partition.is_file() and partition.stat().st_size > 0):
                return {"status": "skipped_cached", "task_key": task_key}

        self.tracker.heartbeat("RUNNING", task_key, {"season": season, "round": rnd, "telemetry": include_telemetry})
        attempts = self.tracker.mark_running(task_key, "openf1", season, rnd, "R", "full" if include_telemetry else "laps")

        try:
            if ck:
                self.acquire_circuit_geometry_mv(circuit_id, ck, season)

            drivers_raw = self.openf1.fetch_drivers(sk)
            laps_raw = self.openf1.fetch_laps(sk)
            stints_raw = self.openf1.fetch_stints(sk)
            pit_raw = self.openf1.fetch_pit(sk)
            rc_raw = self.openf1.fetch_race_control(sk)
            wx_raw = self.openf1.fetch_weather(sk)
            pos_raw = self.openf1.fetch_position(sk)
            int_raw = self.openf1.fetch_intervals(sk)

            if not laps_raw or not drivers_raw:
                raise RuntimeError("404 OpenF1 laps or drivers empty")

            drv_map: Dict[int, Dict[str, str]] = {}
            for d in drivers_raw:
                dn = int(d["driver_number"])
                drv_map[dn] = {
                    "code": str(d.get("name_acronym") or f"#{dn}"),
                    "name": str(d.get("full_name") or ""),
                    "constructor": _slugify(str(d.get("team_name") or "unknown")),
                }

            t0 = pd.to_datetime(item["date_start"], utc=True)

            # Index stints by (driver_number, lap)
            stint_lookup: Dict[Tuple[int, int], Tuple[int, str, int]] = {}
            for st in stints_raw:
                dn = int(st["driver_number"])
                s_num = int(st.get("stint_number") or 1)
                comp = str(st.get("compound") or "UNKNOWN").upper()
                l_start = int(st.get("lap_start") or 1)
                l_end = int(st.get("lap_end") or l_start)
                age_start = int(st.get("tyre_age_at_start") or 0)
                for l in range(l_start, l_end + 1):
                    stint_lookup[(dn, l)] = (s_num, comp, age_start + (l - l_start) + 1)

            # Index pit stops by (driver_number, lap_number)
            pit_lookup: Dict[Tuple[int, int], float] = {}
            for p in pit_raw:
                dn = int(p["driver_number"])
                ln = int(p.get("lap_number") or 0)
                dur = p.get("pit_duration")
                if dur is not None:
                    pit_lookup[(dn, ln)] = float(dur) * 1000.0

            # Build time-sorted position & interval dataframes for nearest-prior lookup at lap completion
            pos_df = pd.DataFrame(pos_raw)
            if not pos_df.empty:
                pos_df["ts"] = pd.to_datetime(pos_df["date"], utc=True, errors="coerce")
                pos_df = pos_df.dropna(subset=["ts"]).sort_values("ts")
            int_df = pd.DataFrame(int_raw)
            if not int_df.empty:
                int_df["ts"] = pd.to_datetime(int_df["date"], utc=True, errors="coerce")
                int_df = int_df.dropna(subset=["ts"]).sort_values("ts")

            pos_by_drv = {int(dn): grp for dn, grp in pos_df.groupby("driver_number")} if not pos_df.empty else {}
            int_by_drv = {int(dn): grp for dn, grp in int_df.groupby("driver_number")} if not int_df.empty else {}

            # Track SC/VSC intervals from race control
            sc_windows: List[Tuple[float, float, str]] = []
            sc_start: Optional[float] = None
            sc_type = "4"
            for rc in sorted(rc_raw, key=lambda x: str(x.get("date") or "")):
                msg = str(rc.get("message") or "").upper()
                ts_s = _parse_iso_s(rc.get("date"), t0)
                if ts_s is None:
                    continue
                if "SAFETY CAR DEPLOYED" in msg or "VIRTUAL SAFETY CAR DEPLOYED" in msg:
                    sc_start = ts_s
                    sc_type = "6" if "VIRTUAL" in msg else "4"
                elif ("ENDING" in msg or "IN THIS LAP" in msg or "GREEN LIGHT" in msg) and sc_start is not None:
                    sc_windows.append((sc_start, ts_s + 20.0, sc_type))
                    sc_start = None

            lap_rows: List[Dict[str, Any]] = []
            for lr in laps_raw:
                dn = int(lr["driver_number"])
                ln = int(lr["lap_number"])
                d_info = drv_map.get(dn, {"code": f"#{dn}", "constructor": "unknown"})
                st_info = stint_lookup.get((dn, ln), (1, "UNKNOWN", ln))
                start_ts = pd.to_datetime(lr.get("date_start"), utc=True, errors="coerce")
                dur_s = lr.get("lap_duration")
                start_s = round((start_ts - t0).total_seconds(), 3) if pd.notna(start_ts) else None
                end_ts = start_ts + pd.to_timedelta(float(dur_s or 90.0), unit="s") if pd.notna(start_ts) else None

                # Lookup position & interval near lap completion
                pos_val = None
                if dn in pos_by_drv and end_ts is not None:
                    pgrp = pos_by_drv[dn]
                    sub = pgrp[pgrp["ts"] <= end_ts]
                    if not sub.empty:
                        pos_val = int(sub.iloc[-1]["position"])

                gap_l = None
                int_v = None
                if dn in int_by_drv and end_ts is not None:
                    igrp = int_by_drv[dn]
                    sub = igrp[igrp["ts"] <= end_ts]
                    if not sub.empty:
                        g_raw = sub.iloc[-1].get("gap_to_leader")
                        i_raw = sub.iloc[-1].get("interval")
                        gap_l = float(g_raw) if isinstance(g_raw, (int, float)) else None
                        int_v = float(i_raw) if isinstance(i_raw, (int, float)) else None

                track_st = "1"
                if start_s is not None:
                    for ws, we, stcode in sc_windows:
                        if ws <= start_s <= we:
                            track_st = stcode
                            break

                is_pit_in = (dn, ln) in pit_lookup
                is_pit_out = bool(lr.get("is_pit_out_lap")) or ((dn, ln - 1) in pit_lookup)
                lap_rows.append(
                    {
                        "season": season,
                        "round_number": rnd,
                        "session_code": "R",
                        "driver_code": d_info["code"],
                        "driver_number": dn,
                        "constructor_id": d_info["constructor"],
                        "lap_number": ln,
                        "position": pos_val,
                        "lap_time_ms": round(float(dur_s) * 1000.0, 1) if dur_s is not None else None,
                        "sector1_ms": round(float(lr["duration_sector_1"]) * 1000.0, 1) if lr.get("duration_sector_1") else None,
                        "sector2_ms": round(float(lr["duration_sector_2"]) * 1000.0, 1) if lr.get("duration_sector_2") else None,
                        "sector3_ms": round(float(lr["duration_sector_3"]) * 1000.0, 1) if lr.get("duration_sector_3") else None,
                        "compound": st_info[1],
                        "tyre_life": st_info[2],
                        "stint": st_info[0],
                        "is_pit_out_lap": is_pit_out,
                        "is_pit_in_lap": is_pit_in,
                        "pit_duration_ms": pit_lookup.get((dn, ln)),
                        "track_status": track_st,
                        "is_accurate": not is_pit_in and not is_pit_out and dur_s is not None,
                        "speed_i1": float(lr["i1_speed"]) if lr.get("i1_speed") else None,
                        "speed_i2": float(lr["i2_speed"]) if lr.get("i2_speed") else None,
                        "speed_fl": None,
                        "speed_st": float(lr["st_speed"]) if lr.get("st_speed") else None,
                        "lap_start_time_s": start_s,
                        "gap_to_leader_s": gap_l,
                        "interval_s": int_v,
                        "source": "openf1",
                    }
                )

            laps_df = pd.DataFrame(lap_rows)
            # Fill missing position via cumulative lap end timestamps if OpenF1 position sparse
            if not laps_df.empty and laps_df["position"].isna().all() and laps_df["lap_start_time_s"].notna().any():
                laps_df["end_s"] = laps_df["lap_start_time_s"] + laps_df["lap_time_ms"].fillna(90000.0) / 1000.0
                laps_df["position"] = laps_df.groupby("lap_number")["end_s"].rank(method="first").astype(int)
                laps_df = laps_df.drop(columns=["end_s"])

            n_laps = self.duck.upsert_df(
                "laps",
                laps_df,
                delete_where="season=? AND round_number=? AND session_code='R'",
                params=[season, rnd],
            )
            self.sqlite.upsert_coverage(
                season, rnd, race_name, circuit_id, "R", "laps_stints",
                "AVAILABLE", n_laps, 20, int(laps_df["driver_code"].nunique()), None,
                "PARTIALLY_SUPPORTED", "openf1", "Laps, sectors, stints, pit stops, intervals"
            )

            # Race control
            if rc_raw:
                rc_rows = [
                    {
                        "season": season,
                        "round_number": rnd,
                        "session_code": "R",
                        "event_time_s": _parse_iso_s(r.get("date"), t0),
                        "utc_time": str(r.get("date") or ""),
                        "lap_number": int(r["lap_number"]) if r.get("lap_number") else None,
                        "category": str(r.get("category") or "Other"),
                        "flag": str(r.get("flag") or "") or None,
                        "scope": str(r.get("scope") or "") or None,
                        "sector": int(r["sector"]) if r.get("sector") else None,
                        "driver_number": int(r["driver_number"]) if r.get("driver_number") else None,
                        "message": str(r.get("message") or ""),
                        "source": "openf1",
                    }
                    for r in rc_raw
                ]
                self.duck.upsert_df(
                    "race_control",
                    pd.DataFrame(rc_rows),
                    delete_where="season=? AND round_number=? AND session_code='R'",
                    params=[season, rnd],
                )
                self.sqlite.upsert_coverage(
                    season, rnd, race_name, circuit_id, "R", "race_control",
                    "AVAILABLE", len(rc_rows), 20, 20, None, "FULLY_SUPPORTED", "openf1"
                )

            # Weather
            if wx_raw:
                wx_rows = [
                    {
                        "season": season,
                        "round_number": rnd,
                        "session_code": "R",
                        "event_time_s": _parse_iso_s(w.get("date"), t0),
                        "air_temp_c": float(w["air_temperature"]) if w.get("air_temperature") is not None else None,
                        "track_temp_c": float(w["track_temperature"]) if w.get("track_temperature") is not None else None,
                        "humidity_pct": float(w["humidity"]) if w.get("humidity") is not None else None,
                        "pressure_mbar": float(w["pressure"]) if w.get("pressure") is not None else None,
                        "rainfall": bool(w.get("rainfall")),
                        "wind_direction_deg": float(w["wind_direction"]) if w.get("wind_direction") is not None else None,
                        "wind_speed_ms": float(w["wind_speed"]) if w.get("wind_speed") is not None else None,
                        "source": "openf1",
                    }
                    for w in wx_raw
                ]
                self.duck.upsert_df(
                    "weather",
                    pd.DataFrame(wx_rows),
                    delete_where="season=? AND round_number=? AND session_code='R'",
                    params=[season, rnd],
                )

            tel_rows = 0
            telemetry_bytes = 0
            if include_telemetry:
                tel_df = self._acquire_session_telemetry(sk, season, rnd, t0, drv_map, laps_df)
                if tel_df.empty:
                    raise RuntimeError("OpenF1 telemetry returned no usable rows for the requested partition")
                path = self.duck.write_telemetry_parquet(season, rnd, "R", tel_df)
                tel_rows = len(tel_df)
                telemetry_bytes = path.stat().st_size
                driver_count = int(tel_df["driver_code"].nunique())
                attributed_rows = int(tel_df["lap_number"].notna().sum())
                self.sqlite.upsert_coverage(
                    season, rnd, race_name, circuit_id, "R", "telemetry",
                    "AVAILABLE", tel_rows, len(drv_map), driver_count, None,
                    "PARTIALLY_SUPPORTED", "openf1",
                    f"{path.name}: {attributed_rows}/{tel_rows} rows attributed to a measured lap window.",
                )

            self.tracker.mark_completed(
                task_key, "openf1", season, rnd, "R", "full" if include_telemetry else "laps",
                attempts, n_laps + tel_rows, bytes_size=telemetry_bytes,
            )
            self.tracker.heartbeat("IDLE", None, {"last_completed": task_key, "laps": n_laps, "telemetry": tel_rows})
            return {"status": "completed", "task_key": task_key, "laps": n_laps, "telemetry_rows": tel_rows}
        except Exception as exc:
            fclass = self.tracker.mark_failed(task_key, "openf1", season, rnd, "R", "full" if include_telemetry else "laps", attempts, exc)
            self.tracker.heartbeat("IDLE", None, {"last_failed": task_key, "failure_class": fclass})
            return {"status": "failed", "task_key": task_key, "failure_class": fclass, "error": str(exc)}

    def _acquire_session_telemetry(
        self,
        session_key: int,
        season: int,
        round_number: int,
        t0: pd.Timestamp,
        drv_map: Dict[int, Dict[str, str]],
        laps_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Downloads OpenF1 car_data + location per driver, synchronizes timestamps, and computes track distance."""
        frames: List[pd.DataFrame] = []
        laps_by_dn = {int(dn): grp for dn, grp in laps_df.groupby("driver_number")} if "driver_number" in laps_df else {}
        for dn, d_info in drv_map.items():
            try:
                cd = self.openf1.fetch_car_data(session_key, driver_number=dn)
                loc = self.openf1.fetch_location(session_key, driver_number=dn)
                if not cd:
                    continue
                cdf = pd.DataFrame(cd)
                cdf["ts"] = pd.to_datetime(cdf["date"], utc=True, errors="coerce")
                cdf = cdf.dropna(subset=["ts"]).sort_values("ts")
                cdf["session_time_s"] = (cdf["ts"] - t0).dt.total_seconds().astype(float)

                # Downsample gently by factor 2 (~1.85 Hz) if >15k rows to keep acquisition & storage super crisp while preserving full curve fidelity
                if len(cdf) > 16000:
                    cdf = cdf.iloc[::2].copy()

                cdf["speed_num"] = pd.to_numeric(cdf.get("speed"), errors="coerce")
                cdf["throttle_num"] = pd.to_numeric(cdf.get("throttle"), errors="coerce")
                brk_raw = pd.to_numeric(cdf.get("brake"), errors="coerce")
                gear_raw = pd.to_numeric(cdf.get("n_gear"), errors="coerce")
                drs_raw = pd.to_numeric(cdf.get("drs"), errors="coerce")
                cdf["rpm_num"] = pd.to_numeric(cdf.get("rpm"), errors="coerce")

                if loc:
                    ldf = pd.DataFrame(loc)
                    ldf["ts"] = pd.to_datetime(ldf["date"], utc=True, errors="coerce")
                    ldf = ldf.dropna(subset=["ts"]).sort_values("ts")
                    ldf["loc_t"] = (ldf["ts"] - t0).dt.total_seconds().astype(float)
                    cdf_t = cdf["session_time_s"].to_numpy()
                    loc_t = ldf["loc_t"].to_numpy()
                    lx = pd.to_numeric(ldf["x"], errors="coerce").to_numpy(dtype=float)
                    ly = pd.to_numeric(ldf["y"], errors="coerce").to_numpy(dtype=float)
                    lz = pd.to_numeric(ldf["z"], errors="coerce").to_numpy(dtype=float)
                    valid_l = np.isfinite(lx) & np.isfinite(ly) & np.isfinite(loc_t)
                    loc_t, lx, ly, lz = loc_t[valid_l], lx[valid_l], ly[valid_l], lz[valid_l]
                    if len(loc_t) > 0:
                        pos_idx = np.searchsorted(loc_t, cdf_t)
                        left_dt = np.where(pos_idx > 0, cdf_t - loc_t[np.clip(pos_idx - 1, 0, len(loc_t) - 1)], np.inf)
                        right_dt = np.where(pos_idx < len(loc_t), loc_t[np.clip(pos_idx, 0, len(loc_t) - 1)] - cdf_t, np.inf)
                        nearest_dt = np.minimum(left_dt, right_dt)
                        span_dt = left_dt + right_dt
                        x_i = np.interp(cdf_t, loc_t, lx, left=np.nan, right=np.nan)
                        y_i = np.interp(cdf_t, loc_t, ly, left=np.nan, right=np.nan)
                        z_i = np.interp(cdf_t, loc_t, lz, left=np.nan, right=np.nan)
                        # Preserve missingness strictly across gaps > 2.5s (no phantom linear interpolation!)
                        excessive_gap = (nearest_dt > 2.5) | ((left_dt > 0.4) & (right_dt > 0.4) & (span_dt > 5.0))
                        x_i = np.where(excessive_gap, np.nan, x_i)
                        y_i = np.where(excessive_gap, np.nan, y_i)
                        z_i = np.where(excessive_gap, np.nan, z_i)
                        prov = np.where(excessive_gap, "missing_loc_gap", np.where(nearest_dt <= 0.4, "car_pos", "interpolation"))
                    else:
                        x_i = y_i = z_i = np.full(len(cdf), np.nan)
                        prov = np.full(len(cdf), "car_only")
                else:
                    x_i = np.full(len(cdf), np.nan)
                    y_i = np.full(len(cdf), np.nan)
                    z_i = np.full(len(cdf), np.nan)
                    prov = np.full(len(cdf), "car_only")

                # Integrate speed_kmh / 3.6 * dt ONLY across valid continuous sampling intervals <= 3.0s
                # Never fabricate 0-speed movement across NaN speed gaps
                spd_raw = cdf["speed_num"].to_numpy(dtype=float)
                spd_valid = np.isfinite(spd_raw)
                dt = np.diff(cdf["session_time_s"].to_numpy(), prepend=cdf["session_time_s"].iloc[0])
                dt = np.where((dt >= 0.0) & (dt <= 3.0) & spd_valid, dt, 0.0)
                spd_ms = np.where(spd_valid, spd_raw / 3.6, 0.0)
                dist_m_cum = np.cumsum(spd_ms * dt)
                dist_m = np.where(spd_valid, dist_m_cum, np.nan)
                prov = np.where(~spd_valid, "missing_speed_gap", prov)

                assigned_laps = _assign_recorded_laps(cdf["session_time_s"].to_numpy(), laps_by_dn.get(dn))

                brk_series = pd.Series(pd.NA, index=range(len(cdf)), dtype="boolean")
                brk_mask = brk_raw.notna().to_numpy()
                brk_series.iloc[brk_mask] = (brk_raw.to_numpy()[brk_mask] > 0)
                gear_series = pd.Series(pd.NA, index=range(len(cdf)), dtype="Int16")
                g_mask = gear_raw.notna().to_numpy()
                gear_series.iloc[g_mask] = gear_raw.to_numpy()[g_mask].astype(np.int16)
                drs_series = pd.Series(pd.NA, index=range(len(cdf)), dtype="Int16")
                d_mask = drs_raw.notna().to_numpy()
                drs_series.iloc[d_mask] = drs_raw.to_numpy()[d_mask].astype(np.int16)

                sub = pd.DataFrame(
                    {
                        "season": np.int32(season),
                        "round_number": np.int32(round_number),
                        "session_code": "R",
                        "driver_code": d_info["code"],
                        "driver_number": np.int32(dn),
                        "lap_number": assigned_laps,
                        "session_time_s": np.round(cdf["session_time_s"].to_numpy(), 3),
                        "distance_m": np.round(dist_m, 2),
                        "relative_distance": np.nan,
                        "speed_kmh": np.round(cdf["speed_num"].to_numpy(dtype=np.float32), 1),
                        "throttle_pct": np.round(cdf["throttle_num"].to_numpy(dtype=np.float32), 1),
                        "brake": brk_series,
                        "gear": gear_series,
                        "rpm": cdf["rpm_num"].to_numpy(dtype=np.float32),
                        "drs": drs_series,
                        "x": np.round(x_i.astype(np.float32), 1),
                        "y": np.round(y_i.astype(np.float32), 1),
                        "z": np.round(z_i.astype(np.float32), 1),
                        "driver_ahead": "",
                        "distance_ahead_m": np.nan,
                        "provenance_source": prov,
                    }
                )
                frames.append(sub)
            except Exception as exc:
                logger.warning("OpenF1 telemetry failed for driver #%d: %s", dn, exc)
                continue

        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def close(self) -> None:
        self.openf1.close()
        self.mv_client.close()
