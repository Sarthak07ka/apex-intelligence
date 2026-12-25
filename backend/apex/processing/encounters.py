from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.map_matching import GeospatialMapMatcher


def _track_status_codes(value: Any) -> set[str]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return set()
    s = str(value).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return {ch for ch in s if ch.isdigit()}


class CompetitiveEncounterEngine:
    """Extracts deduplicated competitive encounters (converted and defended) from race data."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def process_race(
        self, season: int, round_number: int, circuit_id: str, tel_df: Optional[pd.DataFrame] = None
    ) -> int:
        laps = self.duck.query_df(
            """
            SELECT driver_code, constructor_id, lap_number, position, lap_time_ms,
                   compound, tyre_life, is_pit_in_lap, is_pit_out_lap,
                   track_status, lap_start_time_s, interval_s
            FROM laps
            WHERE season=? AND round_number=? AND session_code='R'
            ORDER BY lap_number, position
            """,
            [season, round_number],
        )
        if laps.empty or "interval_s" not in laps.columns:
            return 0

        # Ensure interval_s is populated; if missing, compute from lap_start_time_s + lap_time_ms
        if laps["interval_s"].isna().all() and laps["lap_start_time_s"].notna().any():
            laps = laps.copy()
            laps["lap_end_s"] = laps["lap_start_time_s"] + laps["lap_time_ms"].fillna(90000.0) / 1000.0
            laps = laps.sort_values(["lap_number", "position"])
            laps["interval_s"] = laps.groupby("lap_number")["lap_end_s"].diff().fillna(0.0)

        circuit = self.sqlite.get_circuit(circuit_id)
        matcher = GeospatialMapMatcher(circuit) if circuit and circuit.get("corners") else None

        # Precompute per-(driver, lap) local distance telemetry if available
        tel_by_drv_lap: Dict[Tuple[str, int], pd.DataFrame] = {}
        if tel_df is not None and not tel_df.empty:
            t_copy = tel_df.copy()
            t_copy["lap_dist_m"] = t_copy["distance_m"] - t_copy.groupby(["driver_code", "lap_number"])["distance_m"].transform("min")
            for (drv, ln), grp in t_copy.groupby(["driver_code", "lap_number"]):
                tel_by_drv_lap[(str(drv), int(ln))] = grp

        # Index laps by (lap_number, position) and (driver_code, lap_number)
        by_lap_pos: Dict[Tuple[int, int], pd.Series] = {}
        by_drv_lap: Dict[Tuple[str, int], pd.Series] = {}
        for _, row in laps.iterrows():
            ln = int(row["lap_number"])
            if pd.notna(row["position"]):
                by_lap_pos[(ln, int(row["position"]))] = row
            by_drv_lap[(str(row["driver_code"]), ln)] = row

        # Track active encounters keyed by (attacker, defender)
        active: Dict[Tuple[str, str], Dict[str, Any]] = {}
        completed: List[Dict[str, Any]] = []

        max_lap = int(laps["lap_number"].max())
        for ln in range(2, max_lap + 1):
            seen_pairs_this_lap = set()
            for pos in range(2, 22):
                att_row = by_lap_pos.get((ln, pos))
                def_row = by_lap_pos.get((ln, pos - 1))
                if att_row is None or def_row is None:
                    continue
                if att_row["is_pit_in_lap"] or att_row["is_pit_out_lap"] or def_row["is_pit_in_lap"] or def_row["is_pit_out_lap"]:
                    continue
                status_codes = _track_status_codes(att_row.get("track_status")) | _track_status_codes(def_row.get("track_status"))
                if status_codes & {"2", "4", "5", "6", "7"}:
                    continue

                gap = att_row.get("interval_s")
                if pd.isna(gap) or gap <= 0.0 or gap > 2.2:
                    continue

                att = str(att_row["driver_code"])
                dfn = str(def_row["driver_code"])
                pair = (att, dfn)
                seen_pairs_this_lap.add(pair)

                if pair not in active:
                    active[pair] = {
                        "attacker": att,
                        "defender": dfn,
                        "attacker_constructor": str(att_row["constructor_id"]),
                        "defender_constructor": str(def_row["constructor_id"]),
                        "lap_start": ln,
                        "lap_end": ln,
                        "start_time_s": float(att_row["lap_start_time_s"]) if pd.notna(att_row["lap_start_time_s"]) else 0.0,
                        "end_time_s": float(att_row["lap_start_time_s"] or 0.0) + float(att_row["lap_time_ms"] or 90000.0) / 1000.0,
                        "gaps": [float(gap)],
                        "attacker_compound": str(att_row["compound"] or "UNKNOWN"),
                        "defender_compound": str(def_row["compound"] or "UNKNOWN"),
                        "attacker_tyre_age": int(att_row["tyre_life"]) if pd.notna(att_row["tyre_life"]) else None,
                        "defender_tyre_age": int(def_row["tyre_life"]) if pd.notna(def_row["tyre_life"]) else None,
                    }
                else:
                    enc = active[pair]
                    enc["lap_end"] = ln
                    enc["end_time_s"] = float(att_row["lap_start_time_s"] or 0.0) + float(att_row["lap_time_ms"] or 90000.0) / 1000.0
                    enc["gaps"].append(float(gap))

            # Finalize encounters that ended this lap (either pass occurred, pitted, or dropped >2.2s)
            to_close = [p for p, enc in active.items() if p not in seen_pairs_this_lap and ln - enc["lap_end"] >= 1]
            for pair in to_close:
                enc = active.pop(pair)
                completed.append(self._finalize_encounter(season, round_number, circuit_id, enc, by_drv_lap, tel_by_drv_lap, matcher))

        for pair, enc in active.items():
            completed.append(self._finalize_encounter(season, round_number, circuit_id, enc, by_drv_lap, tel_by_drv_lap, matcher))

        if not completed:
            self.duck.delete_rows("competitive_encounters", "season=? AND round_number=?", [season, round_number])
            return 0
        df = pd.DataFrame(completed)
        return self.duck.upsert_df(
            "competitive_encounters",
            df,
            delete_where="season=? AND round_number=?",
            params=[season, round_number],
        )

    def _finalize_encounter(
        self,
        season: int,
        round_number: int,
        circuit_id: str,
        enc: Dict[str, Any],
        by_drv_lap: Dict[Tuple[str, int], pd.Series],
        tel_by_drv_lap: Dict[Tuple[str, int], pd.DataFrame],
        matcher: Optional[GeospatialMapMatcher],
    ) -> Dict[str, Any]:
        att, dfn = enc["attacker"], enc["defender"]
        ln_end = enc["lap_end"]
        next_att = by_drv_lap.get((att, ln_end + 1))
        next_dfn = by_drv_lap.get((dfn, ln_end + 1))

        converted = False
        defended = False
        event_class = "DROPPED_BACK"

        if next_att is not None and next_dfn is not None:
            if not next_att["is_pit_in_lap"] and not next_dfn["is_pit_in_lap"]:
                p_att = next_att.get("position")
                p_dfn = next_dfn.get("position")
                if pd.notna(p_att) and pd.notna(p_dfn) and int(p_att) < int(p_dfn):
                    converted = True
                    event_class = "CONVERTED_PASS"
                else:
                    defended = True
                    event_class = "SUCCESSFUL_DEFENCE"
            else:
                # Censored outcome: pit interruption is neither converted nor defended
                converted = False
                defended = False
                event_class = "INTERRUPTED_PIT"
        else:
            # Censored outcome: race end or retirement is neither converted nor defended
            converted = False
            defended = False
            event_class = "RACE_END_OR_DNF"

        gaps = enc["gaps"]
        entry_gap = gaps[0]
        min_gap = min(gaps)
        dur = max(25.0, enc["end_time_s"] - enc["start_time_s"])
        closing_rate = round((entry_gap - gaps[-1]) / max(1.0, dur / 90.0), 3)

        origin_corner = None
        conversion_corner = None
        conf = 0.78 if tel_by_drv_lap else 0.65

        if matcher is not None:
            # Find closest approach telemetry sample during the final encounter lap
            gtel = tel_by_drv_lap.get((att, ln_end))
            dtel = tel_by_drv_lap.get((dfn, ln_end))
            if gtel is not None and not gtel.empty:
                valid = gtel.dropna(subset=["distance_ahead_m", "lap_dist_m"]) if "distance_ahead_m" in gtel.columns else pd.DataFrame()
                if not valid.empty:
                    idx = valid["distance_ahead_m"].idxmin()
                    row = valid.loc[idx]
                    m = matcher.match_point(
                        x=float(row["x"]) if pd.notna(row["x"]) else None,
                        y=float(row["y"]) if pd.notna(row["y"]) else None,
                        lap_distance_m=float(row["lap_dist_m"]),
                    )
                    conversion_corner = m.get("corner_number")
                    conf = 0.88
                elif dtel is not None and not dtel.empty and "x" in gtel.columns and "x" in dtel.columns:
                    # Compute Euclidean XY proximity strictly within 2.5s nearest-neighbor gap
                    at = gtel["session_time_s"].to_numpy(dtype=float)
                    dt = dtel["session_time_s"].to_numpy(dtype=float)
                    dx_raw = pd.to_numeric(dtel["x"], errors="coerce").to_numpy(dtype=float)
                    dy_raw = pd.to_numeric(dtel["y"], errors="coerce").to_numpy(dtype=float)
                    d_ok = np.isfinite(dt) & np.isfinite(dx_raw) & np.isfinite(dy_raw)
                    in_r = (at >= dt[0]) & (at <= dt[-1]) & np.isfinite(gtel["x"].to_numpy(dtype=float))
                    if in_r.sum() > 5 and d_ok.sum() >= 5:
                        at_v = at[in_r]
                        ax_v = gtel["x"].to_numpy(dtype=float)[in_r]
                        ay_v = gtel["y"].to_numpy(dtype=float)[in_r]
                        pos_dt = np.searchsorted(dt[d_ok], at_v)
                        dt_l = np.where(pos_dt > 0, at_v - dt[d_ok][np.clip(pos_dt - 1, 0, d_ok.sum() - 1)], np.inf)
                        dt_r = np.where(pos_dt < d_ok.sum(), dt[d_ok][np.clip(pos_dt, 0, d_ok.sum() - 1)] - at_v, np.inf)
                        gap_mask = np.minimum(dt_l, dt_r) <= 2.5
                        dx_i = np.where(gap_mask, np.interp(at_v, dt[d_ok], dx_raw[d_ok], left=np.nan, right=np.nan), np.nan)
                        dy_i = np.where(gap_mask, np.interp(at_v, dt[d_ok], dy_raw[d_ok], left=np.nan, right=np.nan), np.nan)
                        sep = np.hypot(ax_v - dx_i, ay_v - dy_i)
                        if not np.all(np.isnan(sep)):
                            min_i = int(np.nanargmin(sep))
                            m = matcher.match_point(x=float(ax_v[min_i]), y=float(ay_v[min_i]))
                            conversion_corner = m.get("corner_number")
                            conf = 0.87
                            # Detect closing onset physically from XY separation decrease (never circular prec[-1]!)
                            if min_i >= 5 and np.isfinite(sep[: min_i + 1]).sum() >= 4:
                                max_pre = int(np.nanargmax(sep[max(0, min_i - 30) : min_i + 1])) + max(0, min_i - 30)
                                m_orig = matcher.match_point(x=float(ax_v[max_pre]), y=float(ay_v[max_pre]))
                                origin_corner = m_orig.get("corner_number")

        eid = f"ENC-{season}-{round_number:02d}-L{enc['lap_start']:02d}-{att}-{dfn}"
        att_age = enc["attacker_tyre_age"]
        def_age = enc["defender_tyre_age"]
        tyre_delta = (def_age - att_age) if (att_age is not None and def_age is not None) else None
        return {
            "encounter_id": eid,
            "season": season,
            "round_number": round_number,
            "circuit_id": circuit_id,
            "attacker": att,
            "defender": dfn,
            "attacker_constructor": enc["attacker_constructor"],
            "defender_constructor": enc["defender_constructor"],
            "lap_start": enc["lap_start"],
            "lap_end": ln_end,
            "start_time_s": round(enc["start_time_s"], 2),
            "end_time_s": round(enc["end_time_s"], 2),
            "duration_s": round(dur, 1),
            "min_gap_s": round(min_gap, 3),
            "entry_gap_s": round(entry_gap, 3),
            "closing_rate_sps": closing_rate,
            "attacker_compound": enc["attacker_compound"],
            "defender_compound": enc["defender_compound"],
            "attacker_tyre_age": enc["attacker_tyre_age"],
            "defender_tyre_age": enc["defender_tyre_age"],
            "tyre_age_delta": tyre_delta,
            "origin_corner": origin_corner,
            "conversion_corner": conversion_corner,
            "converted": converted,
            "defended": defended,
            "event_class": event_class,
            "confidence": round(conf, 2),
            "evidence_json": json.dumps(
                {
                    "laps_observed": len(gaps),
                    "gap_trajectory_s": [round(g, 3) for g in gaps[:10]],
                    "telemetry_supported": bool(tel_by_drv_lap),
                }
            ),
        }
