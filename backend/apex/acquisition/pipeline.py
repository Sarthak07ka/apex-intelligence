from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from apex.acquisition.fastf1_client import FastF1Client
from apex.acquisition.jolpica_client import JolpicaClient, parse_lap_time_to_ms
from apex.acquisition.manifest import AcquisitionTracker, FailureClass
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.canonical import (
    format_session_datetime_utc,
    normalize_circuit_id,
    normalize_constructor_id,
    normalize_grid_position,
    normalize_result_position,
    resolve_jolpica_driver_code,
    should_replace_bundle,
    telemetry_readiness_tier,
)

logger = logging.getLogger(__name__)


# Official FIA pre-race Grand Prix scheduled race distances / lap counts
# Used ONLY when circuit geometry length is absent; NEVER derived from post-race completed laps.
_PRERACE_CIRCUIT_SCHEDULED_LAPS = {
    "bahrain": 57,
    "jeddah": 50,
    "albert_park": 58,
    "baku": 51,
    "miami": 57,
    "imola": 63,
    "monaco": 78,
    "catalunya": 66,
    "villeneuve": 70,
    "red_bull_ring": 71,
    "silverstone": 52,
    "hungaroring": 70,
    "spa": 44,
    "zandvoort": 72,
    "monza": 53,
    "marina_bay": 62,
    "suzuka": 53,
    "losail": 57,
    "americas": 56,
    "rodriguez": 71,
    "interlagos": 71,
    "vegas": 50,
    "yas_marina": 58,
    "shanghai": 56,
    "ricard": 53,
}


def estimate_prerace_scheduled_laps(circuit_id: str, sqlite_store: SQLiteStore) -> Optional[int]:
    """
    Computes scheduled race distance strictly from pre-race FIA distance rule
    (ceil(305000m / length_m), Monaco 260000m) or known circuit metadata — NEVER post-race laps!
    """
    cid = str(circuit_id or "").lower().strip()
    if cid in _PRERACE_CIRCUIT_SCHEDULED_LAPS:
        return _PRERACE_CIRCUIT_SCHEDULED_LAPS[cid]
    circ = sqlite_store.get_circuit(cid)
    if circ and circ.get("length_m") and float(circ["length_m"]) > 500.0:
        import math
        length_m = float(circ["length_m"])
        target_dist = 260000.0 if "monaco" in cid else 305000.0
        # FIA Article 5.4: minimum whole number of laps exceeding 305km (or 260km Monaco)
        return int(math.ceil(target_dist / length_m))
    return None


def _clean_slug(val: str) -> str:
    return (
        val.lower()
        .strip()
        .replace(" ", "_")
        .replace("-", "_")
        .replace("'", "")
        .replace(".", "")
    )


class HistoricalAcquisitionPipeline:
    """Autonomous, resumable acquisition pipeline across Jolpica, FastF1, and OpenF1."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self.tracker = AcquisitionTracker(self.sqlite)
        self.jolpica = JolpicaClient()
        self.fastf1 = FastF1Client()

    def acquire_calendars_and_metadata(
        self, seasons: List[int], include_jolpica_laps: bool = False
    ) -> Dict[str, Any]:
        today_str = date.today().isoformat()
        races_rows: List[Dict[str, Any]] = []
        sessions_rows: List[Dict[str, Any]] = []
        total_completed = 0
        pruned_orphans = 0
        failed_calendars: List[Dict[str, Any]] = []

        # Preserve enriched fields written by earlier acquisition runs when metadata is refreshed.
        existing_races = {
            (int(r["season"]), int(r["round_number"])): r
            for r in self.duck.query("SELECT season, round_number, total_laps FROM races")
        }
        existing_sessions = {
            (int(r["season"]), int(r["round_number"]), str(r["session_code"])): r
            for r in self.duck.query(
                "SELECT season, round_number, session_code, openf1_session_key, openf1_meeting_key, session_name, session_date_utc FROM sessions"
            )
        }

        for season in seasons:
            task_key = f"jolpica:{season}:00:CALENDAR"
            self.tracker.heartbeat("RUNNING", task_key, {"season": season})
            attempts = self.tracker.mark_running(task_key, "jolpica", season, 0, "", "calendar")
            try:
                cal = self.jolpica.fetch_season_calendar(season)
                if not cal:
                    self.tracker.mark_failed(
                        task_key, "jolpica", season, 0, "", "calendar", attempts,
                        RuntimeError(f"Empty calendar returned for {season} (not published yet)"),
                    )
                    failed_calendars.append({"season": season, "error": "empty_calendar"})
                    continue
                self.tracker.mark_completed(
                    task_key, "jolpica", season, 0, "", "calendar", attempts, len(cal)
                )
            except Exception as exc:
                self.tracker.mark_failed(task_key, "jolpica", season, 0, "", "calendar", attempts, exc)
                logger.exception("Failed calendar for %s: %s", season, exc)
                failed_calendars.append({"season": season, "error": str(exc)[:200]})
                continue

            valid_rounds = {int(r["round"]) for r in cal if r.get("round") is not None}
            # Quarantine orphan Jolpica rounds absent from the refreshed calendar for this season.
            if valid_rounds:
                existing_season_races = self.duck.query(
                    "SELECT round_number, status, source FROM races WHERE season = ? AND source = 'jolpica'",
                    [season],
                )
                for er in existing_season_races:
                    er_rnd = int(er["round_number"])
                    if er_rnd not in valid_rounds and str(er.get("status") or "") != "CANCELLED":
                        with self.duck._lock, self.duck._connect() as conn:
                            conn.execute(
                                "UPDATE races SET status='CANCELLED' WHERE season=? AND round_number=? AND source='jolpica'",
                                [season, er_rnd],
                            )
                            conn.execute(
                                "UPDATE sessions SET status='CANCELLED' WHERE season=? AND round_number=? AND source='jolpica'",
                                [season, er_rnd],
                            )
                        pruned_orphans += 1
                        logger.warning("Quarantined orphan Jolpica round %d R%02d (absent from refreshed calendar)", season, er_rnd)

            for r in cal:
                rnd = int(r["round"])
                race_date = str(r.get("date") or "")
                circ = r.get("Circuit", {})
                loc = circ.get("Location", {})
                raw_cid = str(circ.get("circuitId") or _clean_slug(circ.get("circuitName", f"c_{rnd}")))
                circuit_id = normalize_circuit_id(raw_cid)
                is_completed = bool(race_date and race_date <= today_str)
                status = "COMPLETED" if is_completed else "SCHEDULED"
                if is_completed:
                    total_completed += 1

                prev_race = existing_races.get((season, rnd), {})
                races_rows.append(
                    {
                        "season": season,
                        "round_number": rnd,
                        "race_name": str(r.get("raceName") or ""),
                        "official_name": str(r.get("raceName") or ""),
                        "circuit_id": circuit_id,
                        "circuit_name": str(circ.get("circuitName") or ""),
                        "country": str(loc.get("country") or ""),
                        "locality": str(loc.get("locality") or ""),
                        "race_date": race_date,
                        "status": status,
                        "total_laps": prev_race.get("total_laps"),
                        "format": "sprint" if r.get("Sprint") else "conventional",
                        "source": "jolpica",
                    }
                )
                prev_r_session = existing_sessions.get((season, rnd, "R"), {})
                sessions_rows.append(
                    {
                        "season": season,
                        "round_number": rnd,
                        "session_code": "R",
                        "session_name": "Race",
                        "session_date_utc": format_session_datetime_utc(race_date, r.get("time") or "14:00:00Z"),
                        "status": status,
                        "openf1_session_key": prev_r_session.get("openf1_session_key"),
                        "openf1_meeting_key": prev_r_session.get("openf1_meeting_key"),
                        "source": "jolpica",
                    }
                )
                if r.get("Qualifying"):
                    q = r["Qualifying"]
                    prev_q_session = existing_sessions.get((season, rnd, "Q"), {})
                    sessions_rows.append(
                        {
                            "season": season,
                            "round_number": rnd,
                            "session_code": "Q",
                            "session_name": "Qualifying",
                            "session_date_utc": format_session_datetime_utc(q.get("date", race_date), q.get("time") or "14:00:00Z"),
                            "status": status,
                            "openf1_session_key": prev_q_session.get("openf1_session_key"),
                            "openf1_meeting_key": prev_q_session.get("openf1_meeting_key"),
                            "source": "jolpica",
                        }
                    )

                # Seed circuit registry if not already present with richer geometry
                if not self.sqlite.get_circuit(circuit_id):
                    self.sqlite.upsert_circuit(
                        {
                            "circuit_id": circuit_id,
                            "layout_version": f"{season}.meta",
                            "season_from": season,
                            "season_to": season,
                            "circuit_name": str(circ.get("circuitName") or circuit_id),
                            "country": str(loc.get("country") or ""),
                            "locality": str(loc.get("locality") or ""),
                            "length_m": None,
                            "rotation_deg": 0.0,
                            "source": "jolpica_metadata_only",
                            "registration_uncertainty_m": None,
                            "overtaking_assistance_type": "ACTIVE_AERO_MOM" if season >= 2026 else "DRS",
                            "geometry": [],
                            "corners": [],
                        }
                    )

        if races_rows:
            self.duck.upsert_df("races", pd.DataFrame(races_rows))
        if sessions_rows:
            self.duck.upsert_df("sessions", pd.DataFrame(sessions_rows))

        # Acquire results & qualifying for completed races
        results_acquired = 0
        for row in races_rows:
            if row["status"] != "COMPLETED":
                continue
            s, rnd, rname, cid = row["season"], row["round_number"], row["race_name"], row["circuit_id"]

            # Race results
            rk = f"jolpica:{s}:{rnd:02d}:R:results"
            if not self.tracker.is_completed(rk) and not self.tracker.is_permanently_unavailable(rk):
                self.tracker.heartbeat("RUNNING", rk, {"season": s, "round": rnd})
                att = self.tracker.mark_running(rk, "jolpica", s, rnd, "R", "results")
                try:
                    res = self.jolpica.fetch_race_results(s, rnd)
                    if not res:
                        # Race may be in current season future or not yet published
                        self.tracker.mark_failed(
                            rk, "jolpica", s, rnd, "R", "results", att, RuntimeError("No results published yet")
                        )
                    else:
                        df = self._normalize_jolpica_race_results(s, rnd, res)
                        n = self.duck.upsert_df(
                            "session_results",
                            df,
                            delete_where="season=? AND round_number=? AND session_code='R' AND source='jolpica'",
                            params=[s, rnd],
                        )
                        # Preserve genuinely pre-race scheduled lap count (never overwrite from post-race winner laps!)
                        sched_laps = estimate_prerace_scheduled_laps(cid, self.sqlite)
                        if sched_laps:
                            self.duck.upsert_df(
                                "races",
                                pd.DataFrame([{**row, "total_laps": sched_laps}]),
                            )
                        self.tracker.mark_completed(rk, "jolpica", s, rnd, "R", "results", att, n)
                        self.sqlite.upsert_coverage(
                            s, rnd, rname, cid, "R", "results", "AVAILABLE", n, 20, len(df), None,
                            "PARTIALLY_SUPPORTED", "jolpica", "Classification & grid results"
                        )
                        results_acquired += 1
                except Exception as exc:
                    self.tracker.mark_failed(rk, "jolpica", s, rnd, "R", "results", att, exc)

            # Qualifying results
            qk = f"jolpica:{s}:{rnd:02d}:Q:results"
            if not self.tracker.is_completed(qk) and not self.tracker.is_permanently_unavailable(qk):
                att = self.tracker.mark_running(qk, "jolpica", s, rnd, "Q", "results")
                try:
                    qres = self.jolpica.fetch_qualifying_results(s, rnd)
                    if qres:
                        qdf = self._normalize_jolpica_qualifying(s, rnd, qres)
                        n = self.duck.upsert_df(
                            "session_results",
                            qdf,
                            delete_where="season=? AND round_number=? AND session_code='Q' AND source='jolpica'",
                            params=[s, rnd],
                        )
                        self.tracker.mark_completed(qk, "jolpica", s, rnd, "Q", "results", att, n)
                        self.sqlite.upsert_coverage(
                            s, rnd, rname, cid, "Q", "results", "AVAILABLE", n, 20, len(qdf), None,
                            "PARTIALLY_SUPPORTED", "jolpica", "Qualifying Q1/Q2/Q3 classification"
                        )
                    else:
                        self.tracker.mark_failed(
                            qk, "jolpica", s, rnd, "Q", "results", att, RuntimeError("No qualifying results published yet")
                        )
                except Exception as exc:
                    self.tracker.mark_failed(qk, "jolpica", s, rnd, "Q", "results", att, exc)

            if include_jolpica_laps:
                self._acquire_jolpica_laps_if_missing(s, rnd, rname, cid)

        self.tracker.heartbeat(
            "IDLE",
            None,
            {
                "completed_races": total_completed,
                "results_acquired": results_acquired,
                "pruned_orphans": pruned_orphans,
                "failed_calendars": len(failed_calendars),
            },
        )
        return {
            "seasons": seasons,
            "races_total": len(races_rows),
            "completed_races": total_completed,
            "pruned_orphans": pruned_orphans,
            "failed_calendars": failed_calendars,
        }

    def _acquire_jolpica_laps_if_missing(self, season: int, round_number: int, race_name: str, circuit_id: str) -> None:
        lk = f"jolpica:{season}:{round_number:02d}:R:laps"
        if self.tracker.is_completed(lk) or self.tracker.is_permanently_unavailable(lk):
            return
        # Skip if FastF1 already loaded laps for this race
        existing = self.duck.query(
            "SELECT COUNT(*) AS cnt FROM laps WHERE season=? AND round_number=? AND session_code='R'",
            [season, round_number],
        )
        if existing and existing[0]["cnt"] > 0:
            return
        att = self.tracker.mark_running(lk, "jolpica", season, round_number, "R", "laps")
        try:
            laps_raw = self.jolpica.fetch_laps(season, round_number)
            pits_raw = self.jolpica.fetch_pitstops(season, round_number)
            if not laps_raw:
                self.tracker.mark_failed(lk, "jolpica", season, round_number, "R", "laps", att, RuntimeError("No lap data available yet"))
                return
            pit_lookup: Dict[Tuple[str, int], float] = {}
            for p in pits_raw:
                did = str(p.get("driverId") or "")
                lap_n = int(p.get("lap") or 0)
                dur = p.get("duration")
                try:
                    pit_ms = parse_lap_time_to_ms(str(dur)) if dur is not None else None
                    pit_lookup[(did, lap_n)] = pit_ms if pit_ms is not None else float(dur) * 1000.0
                except Exception:
                    pass

            # Build canonical driverId -> (driver_code, driver_number, constructor_id) map from session_results
            res_rows = self.duck.query(
                "SELECT driver_code, driver_number, constructor_id, driver_name FROM session_results WHERE season=? AND round_number=? AND session_code='R'",
                [season, round_number],
            )
            code_to_meta: Dict[str, Tuple[str, Optional[int], str]] = {}
            surname_to_code: Dict[str, str] = {}
            for rr in res_rows:
                code = str(rr["driver_code"]).upper()
                cid_norm = normalize_constructor_id(str(rr["constructor_id"]), season=season)
                code_to_meta[code] = (code, rr["driver_number"], cid_norm)
                surname_to_code[code.lower()] = code
                parts = str(rr["driver_name"]).lower().split()
                if parts:
                    surname_to_code[parts[-1]] = code

            # Pull any known SC/VSC/red-flag laps from race_control if present
            non_green_laps: set[int] = set()
            rc_rows = self.duck.query(
                "SELECT lap_number, flag, message FROM race_control WHERE season=? AND round_number=? AND session_code='R' AND lap_number IS NOT NULL",
                [season, round_number],
            )
            for rc in rc_rows:
                msg = str(rc.get("message") or "").upper()
                flg = str(rc.get("flag") or "").upper()
                if flg == "RED" or "SAFETY CAR" in msg or "VIRTUAL SAFETY CAR" in msg or "RED FLAG" in msg:
                    try:
                        non_green_laps.add(int(rc["lap_number"]))
                    except (TypeError, ValueError):
                        pass

            rows: List[Dict[str, Any]] = []
            cum_time_s: Dict[str, Optional[float]] = {}
            for lap_obj in laps_raw:
                ln = int(lap_obj["number"])
                for t in lap_obj.get("Timings", []):
                    did = str(t.get("driverId") or "")
                    code = resolve_jolpica_driver_code(did, surname_to_code)
                    _, dnum, cid = code_to_meta.get(code, (code, None, "unknown"))
                    ms = parse_lap_time_to_ms(t.get("time"))
                    prev_s = cum_time_s.get(did, 0.0)
                    # Propagate NaN/None for missing lap times instead of fabricating 0s!
                    if ms is None or ms <= 0:
                        lap_start_val: Optional[float] = None
                        cum_time_s[did] = None
                        ms_val: float = float("nan")
                    elif prev_s is None:
                        lap_start_val = None
                        cum_time_s[did] = None
                        ms_val = float(ms)
                    else:
                        lap_start_val = round(prev_s, 3)
                        cum_time_s[did] = prev_s + (ms / 1000.0)
                        ms_val = float(ms)
                    is_pit_in = (did, ln) in pit_lookup
                    is_pit_out = (did, ln - 1) in pit_lookup
                    is_sc_or_red = ln in non_green_laps
                    is_accurate = (ms is not None and ms > 0) and (not is_pit_in) and (not is_pit_out) and (not is_sc_or_red)
                    rows.append(
                        {
                            "season": season,
                            "round_number": round_number,
                            "session_code": "R",
                            "driver_code": code,
                            "driver_number": dnum,
                            "constructor_id": cid,
                            "lap_number": ln,
                            "position": int(t["position"]) if t.get("position") else None,
                            "lap_time_ms": ms_val,
                            "sector1_ms": None,
                            "sector2_ms": None,
                            "sector3_ms": None,
                            "compound": None,
                            "tyre_life": None,
                            "stint": None,
                            "is_pit_out_lap": is_pit_out,
                            "is_pit_in_lap": is_pit_in,
                            "pit_duration_ms": pit_lookup.get((did, ln)),
                            "track_status": "4" if is_sc_or_red else "1",
                            "is_accurate": is_accurate,
                            "speed_i1": None,
                            "speed_i2": None,
                            "speed_fl": None,
                            "speed_st": None,
                            "lap_start_time_s": lap_start_val,
                            "gap_to_leader_s": None,
                            "interval_s": None,
                            "source": "jolpica",
                        }
                    )
            if rows:
                df = pd.DataFrame(rows)
                n = self.duck.upsert_df(
                    "laps",
                    df,
                    delete_where="season=? AND round_number=? AND session_code='R' AND source='jolpica'",
                    params=[season, round_number],
                )
                self.tracker.mark_completed(lk, "jolpica", season, round_number, "R", "laps", att, n)
                self.sqlite.upsert_coverage(
                    season, round_number, race_name, circuit_id, "R", "laps", "AVAILABLE", n, 20,
                    df["driver_code"].nunique(), None, "PARTIALLY_SUPPORTED", "jolpica",
                    "Lap times and pit stops (no car telemetry)"
                )
        except Exception as exc:
            self.tracker.mark_failed(lk, "jolpica", season, round_number, "R", "laps", att, exc)

    def acquire_fastf1_race(
        self,
        season: int,
        round_number: int,
        session_code: str = "R",
        load_telemetry: bool = True,
        force: bool = False,
    ) -> Dict[str, Any]:
        task_key = f"fastf1:{season}:{round_number:02d}:{session_code}:{'full' if load_telemetry else 'laps'}"
        if not force and self.tracker.is_completed(task_key):
            return {"status": "skipped_cached", "task_key": task_key}

        race_rows = self.duck.query(
            "SELECT race_name, circuit_id FROM races WHERE season=? AND round_number=?",
            [season, round_number],
        )
        race_name = race_rows[0]["race_name"] if race_rows else f"{season} Round {round_number}"
        circuit_id = race_rows[0]["circuit_id"] if race_rows else f"circuit_{season}_{round_number}"

        self.tracker.heartbeat("RUNNING", task_key, {"season": season, "round": round_number, "session": session_code})
        attempts = self.tracker.mark_running(task_key, "fastf1", season, round_number, session_code, "bundle")
        try:
            sess = self.fastf1.load_session(season, round_number, session_code, load_telemetry=load_telemetry)
            bundle = self.fastf1.extract_session_bundle(
                sess, season, round_number, session_code, circuit_id, load_telemetry=load_telemetry
            )

            res_df = bundle["results"]
            laps_df = bundle["laps"]
            rc_df = bundle["race_control"]
            w_df = bundle["weather"]
            tel_df = bundle["telemetry"]
            tel_meta = bundle.get("telemetry_meta") or {}
            circ = bundle["circuit"]

            existing_laps = self.duck.query(
                "SELECT COUNT(*) AS cnt, COUNT(DISTINCT driver_code) AS drv, MAX(source) AS src FROM laps WHERE season=? AND round_number=? AND session_code=?",
                [season, round_number, session_code],
            )
            ex_rows = int(existing_laps[0]["cnt"]) if existing_laps else 0
            ex_drvs = int(existing_laps[0]["drv"]) if existing_laps else 0
            ex_src = str(existing_laps[0]["src"] or "") if existing_laps else ""
            new_drvs = int(laps_df["driver_code"].nunique()) if not laps_df.empty else 0

            if ex_rows > 0 and not should_replace_bundle(ex_src, ex_rows, ex_drvs, "fastf1", len(laps_df), new_drvs, force=force):
                self.tracker.heartbeat("IDLE", None, {"skipped_richer_existing": task_key})
                return {
                    "status": "skipped_richer_existing",
                    "task_key": task_key,
                    "existing_source": ex_src,
                    "existing_rows": ex_rows,
                    "existing_drivers": ex_drvs,
                    "new_rows": len(laps_df),
                    "new_drivers": new_drvs,
                }

            if not res_df.empty:
                self.duck.upsert_df(
                    "session_results",
                    res_df,
                    delete_where="season=? AND round_number=? AND session_code=?",
                    params=[season, round_number, session_code],
                )
                self.sqlite.upsert_coverage(
                    season, round_number, race_name, circuit_id, session_code, "results",
                    "AVAILABLE", len(res_df), 20, len(res_df), None, "FULLY_SUPPORTED", "fastf1"
                )
            if not laps_df.empty:
                self.duck.upsert_df(
                    "laps",
                    laps_df,
                    delete_where="season=? AND round_number=? AND session_code=?",
                    params=[season, round_number, session_code],
                )
                self.sqlite.upsert_coverage(
                    season, round_number, race_name, circuit_id, session_code, "laps_stints",
                    "AVAILABLE", len(laps_df), 20, new_drvs, None,
                    "FULLY_SUPPORTED", "fastf1", "Laps, sectors, compounds, stints, intervals"
                )
            if not rc_df.empty:
                self.duck.upsert_df(
                    "race_control",
                    rc_df,
                    delete_where="season=? AND round_number=? AND session_code=?",
                    params=[season, round_number, session_code],
                )
                self.sqlite.upsert_coverage(
                    season, round_number, race_name, circuit_id, session_code, "race_control",
                    "AVAILABLE", len(rc_df), 20, 20, None, "FULLY_SUPPORTED", "fastf1"
                )
            if not w_df.empty:
                self.duck.upsert_df(
                    "weather",
                    w_df,
                    delete_where="season=? AND round_number=? AND session_code=?",
                    params=[season, round_number, session_code],
                )
                self.sqlite.upsert_coverage(
                    season, round_number, race_name, circuit_id, session_code, "weather",
                    "AVAILABLE", len(w_df), 20, 20, 0.017, "FULLY_SUPPORTED", "fastf1"
                )
            tel_rows = 0
            tel_tier = "UNAVAILABLE"
            if load_telemetry and not tel_df.empty:
                tel_drvs = int(tel_df["driver_code"].nunique())
                expected_drvs = int(
                    tel_meta.get("expected_drivers")
                    or (len(res_df) if not res_df.empty else 0)
                    or new_drvs
                    or 20
                )
                failed_drvs = int(tel_meta.get("failed_drivers") or 0)
                parq_path = self.duck.telemetry_path(season, round_number, session_code)
                write_tel = True
                if parq_path.exists() and not force:
                    try:
                        prev_tel = self.duck.query_telemetry_parquet(season, round_number, session_code)
                        prev_tel_drvs = int(prev_tel["driver_code"].nunique()) if not prev_tel.empty else 0
                        write_tel = should_replace_bundle(
                            ex_src or "unknown", len(prev_tel), prev_tel_drvs, "fastf1", len(tel_df), tel_drvs, force=False
                        )
                    except Exception:
                        write_tel = True
                if write_tel:
                    p = self.duck.write_telemetry_parquet(season, round_number, session_code, tel_df)
                    tel_rows = len(tel_df)
                    tel_tier = telemetry_readiness_tier(tel_drvs, expected_drvs)
                    notes = f"Parquet zstd: {p.name}"
                    if tel_tier != "FULLY_SUPPORTED" or failed_drvs > 0:
                        err_keys = ",".join(sorted((tel_meta.get("driver_errors") or {}).keys())[:10])
                        notes += f"; drivers={tel_drvs}/{expected_drvs}, failed={failed_drvs}"
                        if err_keys:
                            notes += f" ({err_keys})"
                    self.sqlite.upsert_coverage(
                        season, round_number, race_name, circuit_id, session_code, "telemetry",
                        "AVAILABLE" if tel_tier == "FULLY_SUPPORTED" else "PARTIAL",
                        tel_rows, expected_drvs, tel_drvs, 3.7,
                        tel_tier, "fastf1", notes
                    )
            if circ is not None:
                self.sqlite.upsert_circuit(circ)

            total_recs = len(laps_df) + tel_rows
            if total_recs <= 0:
                raise RuntimeError("FastF1 bundle returned zero lap and telemetry rows")
            self.tracker.mark_completed(
                task_key, "fastf1", season, round_number, session_code, "bundle", attempts, total_recs
            )
            self.tracker.heartbeat("IDLE", None, {"last_completed": task_key, "telemetry_rows": tel_rows})
            return {
                "status": "completed",
                "task_key": task_key,
                "laps": len(laps_df),
                "telemetry_rows": tel_rows,
                "telemetry_tier": tel_tier,
                "corners": len(circ["corners"]) if circ else 0,
            }
        except Exception as exc:
            fclass = self.tracker.mark_failed(
                task_key, "fastf1", season, round_number, session_code, "bundle", attempts, exc
            )
            self.tracker.heartbeat("IDLE", None, {"last_error": str(exc)[:200], "failure_class": fclass})
            return {"status": "failed", "task_key": task_key, "failure_class": fclass, "error": str(exc)}

    def _normalize_jolpica_race_results(
        self, season: int, round_number: int, results: List[Dict[str, Any]]
    ) -> pd.DataFrame:
        rows: List[Dict[str, Any]] = []
        for r in results:
            drv = r.get("Driver", {})
            con = r.get("Constructor", {})
            code = str(drv.get("code") or drv.get("driverId", "UNK")[:3]).upper()
            dnum = int(drv["permanentNumber"]) if str(drv.get("permanentNumber", "")).isdigit() else None
            fl = r.get("FastestLap", {})
            fl_rank = int(fl["rank"]) if str(fl.get("rank", "")).isdigit() else None
            status_val = str(r.get("status") or "Unknown")
            raw_grid = int(r["grid"]) if str(r.get("grid", "")).isdigit() else None
            raw_pos = int(r["position"]) if str(r.get("position", "")).isdigit() else None
            pos_text = str(r.get("positionText") or "") or None
            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": "R",
                    "driver_code": code,
                    "driver_number": dnum,
                    "driver_name": f"{drv.get('givenName', '')} {drv.get('familyName', '')}".strip(),
                    "constructor_id": normalize_constructor_id(str(con.get("constructorId") or "unknown"), season=season),
                    "constructor_name": str(con.get("name") or "Unknown"),
                    "grid_position": normalize_grid_position(raw_grid),
                    "position": normalize_result_position(raw_pos, status=status_val, position_text=pos_text),
                    "status": status_val,
                    "points": float(r.get("points") or 0.0),
                    "laps_completed": int(r["laps"]) if str(r.get("laps", "")).isdigit() else None,
                    "time_text": r.get("Time", {}).get("time") if isinstance(r.get("Time"), dict) else None,
                    "q1_ms": None,
                    "q2_ms": None,
                    "q3_ms": None,
                    "fastest_lap_rank": fl_rank,
                    "source": "jolpica",
                }
            )
        return pd.DataFrame(rows)

    def _normalize_jolpica_qualifying(
        self, season: int, round_number: int, results: List[Dict[str, Any]]
    ) -> pd.DataFrame:
        rows: List[Dict[str, Any]] = []
        for r in results:
            drv = r.get("Driver", {})
            con = r.get("Constructor", {})
            code = str(drv.get("code") or drv.get("driverId", "UNK")[:3]).upper()
            dnum = int(drv["permanentNumber"]) if str(drv.get("permanentNumber", "")).isdigit() else None
            rows.append(
                {
                    "season": season,
                    "round_number": round_number,
                    "session_code": "Q",
                    "driver_code": code,
                    "driver_number": dnum,
                    "driver_name": f"{drv.get('givenName', '')} {drv.get('familyName', '')}".strip(),
                    "constructor_id": normalize_constructor_id(str(con.get("constructorId") or "unknown"), season=season),
                    "constructor_name": str(con.get("name") or "Unknown"),
                    "grid_position": None,
                    "position": int(r["position"]) if str(r.get("position", "")).isdigit() else None,
                    "status": "Qualified",
                    "points": 0.0,
                    "laps_completed": None,
                    "time_text": r.get("Q3") or r.get("Q2") or r.get("Q1"),
                    "q1_ms": parse_lap_time_to_ms(r.get("Q1")),
                    "q2_ms": parse_lap_time_to_ms(r.get("Q2")),
                    "q3_ms": parse_lap_time_to_ms(r.get("Q3")),
                    "fastest_lap_rank": None,
                    "source": "jolpica",
                }
            )
        return pd.DataFrame(rows)

    def close(self) -> None:
        self.jolpica.close()
