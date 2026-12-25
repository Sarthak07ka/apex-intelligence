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


def _compute_evidence_confidence(
    *,
    has_telemetry_crossing: bool,
    has_interval_obs: bool,
    has_lap_pace_obs: bool,
    has_rc_or_pit_corroboration: bool,
    pos_jump_att: int,
    ambiguity_penalty: float = 0.0,
) -> float:
    """
    Computes evidence-grounded classification confidence in [0.15, 0.98]
    solely from observable supporting channels (never a fixed placeholder).
    """
    score = 0.34  # Positional inversion across consecutive completed laps
    if pos_jump_att == 1:
        score += 0.14
    elif pos_jump_att == 2:
        score += 0.07
    else:
        score -= min(0.22, 0.06 * max(0, pos_jump_att - 2))

    if has_interval_obs:
        score += 0.12
    if has_lap_pace_obs:
        score += 0.10
    if has_rc_or_pit_corroboration:
        score += 0.18
    if has_telemetry_crossing:
        score += 0.24
    score -= ambiguity_penalty
    return round(float(max(0.15, min(0.98, score))), 3)


class OvertakeIntelligenceEngine:
    """Generalisable overtake classifier, forensic autopsy builder, and reference validator."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def process_race(
        self, season: int, round_number: int, circuit_id: str, tel_df: Optional[pd.DataFrame] = None
    ) -> int:
        laps = self.duck.query_df(
            """
            SELECT driver_code, driver_number, constructor_id, lap_number, position,
                   lap_time_ms, compound, tyre_life, is_pit_in_lap, is_pit_out_lap,
                   pit_duration_ms, track_status, lap_start_time_s, interval_s, speed_st
            FROM laps
            WHERE season=? AND round_number=? AND session_code='R'
            ORDER BY lap_number, position
            """,
            [season, round_number],
        )
        if laps.empty:
            return 0

        results = self.duck.query_df(
            """
            SELECT driver_code, grid_position, position, status, laps_completed
            FROM session_results
            WHERE season=? AND round_number=? AND session_code='R'
            """,
            [season, round_number],
        )
        res_map = {str(r["driver_code"]): r for _, r in results.iterrows()} if not results.empty else {}

        # Load real competitive_encounters so overtakes.encounter_id never dangles (B14)
        enc_df = self.duck.query_df(
            """
            SELECT encounter_id, attacker, defender, lap_start, lap_end
            FROM competitive_encounters
            WHERE season=? AND round_number=?
            """,
            [season, round_number],
        )
        enc_lookup: Dict[Tuple[str, str], List[Tuple[str, int, int]]] = {}
        if not enc_df.empty:
            for _, er in enc_df.iterrows():
                key = (str(er["attacker"]), str(er["defender"]))
                enc_lookup.setdefault(key, []).append(
                    (str(er["encounter_id"]), int(er["lap_start"]), int(er["lap_end"]))
                )

        def _match_encounter_id(att_code: str, def_code: str, pass_lap: int) -> Optional[str]:
            cands = enc_lookup.get((att_code, def_code))
            if not cands:
                return None
            hits = [c for c in cands if c[1] <= pass_lap <= c[2] + 1]
            if not hits:
                return None
            hits.sort(key=lambda c: (abs(c[2] - (pass_lap - 1)), c[1]))
            return hits[0][0]

        rc_df = self.duck.query_df(
            """
            SELECT lap_number, category, flag, message
            FROM race_control
            WHERE season=? AND round_number=? AND session_code='R'
            """,
            [season, round_number],
        )
        sc_laps: set[int] = set()
        yellow_laps: set[int] = set()
        if not rc_df.empty:
            for _, r in rc_df.iterrows():
                msg = str(r.get("message") or "").upper()
                flg = str(r.get("flag") or "").upper()
                if "CHEQUERED" in msg or "CHECKERED" in msg or flg in ("CHEQUERED", "CHECKERED"):
                    continue
                if pd.isna(r.get("lap_number")):
                    continue
                ln_rc = int(r["lap_number"])
                is_sc_routine = any(
                    p in msg for p in ("ALL CARS MAY OVERTAKE", "SAFETY CAR IN THIS LAP", "ENDING")
                )
                if (
                    "VIRTUAL SAFETY CAR" in msg
                    or ("SAFETY CAR" in msg and not is_sc_routine)
                    or "RED FLAG" in msg
                    or flg == "RED"
                ):
                    sc_laps.update([ln_rc, ln_rc + 1])
                elif flg == "YELLOW" or "YELLOW" in msg:
                    yellow_laps.update([ln_rc, ln_rc + 1])

        # Detect unflagged red-flag stoppages from mass extreme pit durations (>300s, >=5 cars on same lap)
        if "pit_duration_ms" in laps.columns:
            long_pits = laps[pd.to_numeric(laps["pit_duration_ms"], errors="coerce") > 300_000.0]
            if not long_pits.empty:
                cars_by_lap = long_pits.groupby("lap_number")["driver_code"].nunique()
                for ln_rf, n_cars in cars_by_lap.items():
                    if int(n_cars) >= 5:
                        sc_laps.update([int(ln_rf), int(ln_rf) + 1])

        circuit = self.sqlite.get_circuit(circuit_id)
        matcher = GeospatialMapMatcher(circuit) if circuit and circuit.get("corners") else None

        # Pre-index telemetry per (driver, lap)
        tel_by_drv_lap: Dict[Tuple[str, int], pd.DataFrame] = {}
        if tel_df is not None and not tel_df.empty:
            t_copy = tel_df.copy()
            t_copy["lap_dist_m"] = t_copy["distance_m"] - t_copy.groupby(["driver_code", "lap_number"])["distance_m"].transform("min")
            for (drv, ln), grp in t_copy.groupby(["driver_code", "lap_number"]):
                tel_by_drv_lap[(str(drv), int(ln))] = grp.sort_values("session_time_s")

        # Index laps by (driver, lap_number)
        by_drv_lap: Dict[Tuple[str, int], pd.Series] = {}
        for _, row in laps.iterrows():
            by_drv_lap[(str(row["driver_code"]), int(row["lap_number"]))] = row

        drivers = sorted(laps["driver_code"].dropna().unique().tolist())
        max_lap = int(laps["lap_number"].max())
        overtakes_rows: List[Dict[str, Any]] = []
        seen_ids = set()
        temp_pairs: set[Tuple[int, str, str]] = set()

        # Check Lap 1 opening-lap exchanges against grid_position
        for drv in drivers:
            l1 = by_drv_lap.get((drv, 1))
            r_info = res_map.get(drv)
            if l1 is None or r_info is None:
                continue
            grid_pos = r_info.get("grid_position")
            pos1 = l1.get("position")
            if pd.notna(grid_pos) and pd.notna(pos1) and int(grid_pos) > 0 and int(pos1) < int(grid_pos):
                # Record aggregate opening-lap positions gained as non-genuine-overtake classification
                oid = f"OVT-{season}-{round_number:02d}-L01-{drv}-GRID"
                if oid not in seen_ids:
                    seen_ids.add(oid)
                    l1_conf = _compute_evidence_confidence(
                        has_telemetry_crossing=False,
                        has_interval_obs=pd.notna(l1.get("interval_s")),
                        has_lap_pace_obs=pd.notna(l1.get("lap_time_ms")),
                        has_rc_or_pit_corroboration=True,
                        pos_jump_att=abs(int(grid_pos) - int(pos1)),
                    )
                    overtakes_rows.append(
                        {
                            "overtake_id": oid,
                            "encounter_id": None,
                            "season": season,
                            "round_number": round_number,
                            "circuit_id": circuit_id,
                            "lap_number": 1,
                            "event_time_s": float(l1["lap_start_time_s"]) if pd.notna(l1["lap_start_time_s"]) else 0.0,
                            "attacker": drv,
                            "defender": "FIELD_L1",
                            "attacker_constructor": str(l1["constructor_id"]),
                            "defender_constructor": "multiple",
                            "new_position": int(pos1),
                            "event_class": "OPENING_LAP",
                            "is_genuine_on_track": False,
                            "confidence": l1_conf,
                            "origin_corner": None,
                            "completion_corner": None,
                            "track_distance_m": None,
                            "speed_delta_kmh": None,
                            "closing_rate_sps": None,
                            "attacker_compound": str(l1["compound"]) if pd.notna(l1.get("compound")) else "UNKNOWN",
                            "defender_compound": "UNKNOWN",
                            "tyre_age_delta": None,
                            "drs_or_assist": None,
                            "autopsy_json": json.dumps(
                                {
                                    "grid_position": int(grid_pos),
                                    "lap1_position": int(pos1),
                                    "classification_reason": "Lap 1 standing-start position change (excluded from green-flag overtaking rate).",
                                }
                            ),
                        }
                    )

        # Pairwise lap-by-lap position inversions for laps >= 2
        for ln in range(2, max_lap + 1):
            for i, d_att in enumerate(drivers):
                prev_att = by_drv_lap.get((d_att, ln - 1))
                curr_att = by_drv_lap.get((d_att, ln))
                if prev_att is None or curr_att is None:
                    continue
                p_att_prev = prev_att.get("position")
                p_att_curr = curr_att.get("position")
                if pd.isna(p_att_prev) or pd.isna(p_att_curr) or int(p_att_curr) >= int(p_att_prev):
                    continue

                for d_def in drivers:
                    if d_def == d_att:
                        continue
                    prev_def = by_drv_lap.get((d_def, ln - 1))
                    curr_def = by_drv_lap.get((d_def, ln))
                    if prev_def is None:
                        continue
                    p_def_prev = prev_def.get("position")
                    if pd.isna(p_def_prev):
                        continue

                    # Was d_att behind d_def on ln - 1?
                    if int(p_att_prev) <= int(p_def_prev):
                        continue

                    # Case A: defender retired during ln - 1 -> ln
                    if curr_def is None or pd.isna(curr_def.get("position")):
                        oid = f"OVT-{season}-{round_number:02d}-L{ln:02d}-{d_att}-{d_def}"
                        has_int = pd.notna(prev_att.get("interval_s")) and pd.notna(curr_att.get("interval_s"))
                        has_pace = pd.notna(prev_att.get("lap_time_ms")) and pd.notna(prev_def.get("lap_time_ms"))
                        pos_jump = abs(int(p_att_prev) - int(p_att_curr))
                        if oid not in seen_ids and int(p_att_prev) - int(p_def_prev) <= 2:
                            ret_conf = _compute_evidence_confidence(
                                has_telemetry_crossing=False,
                                has_interval_obs=has_int,
                                has_lap_pace_obs=has_pace,
                                has_rc_or_pit_corroboration=True,
                                pos_jump_att=pos_jump,
                            )
                            seen_ids.add(oid)
                            overtakes_rows.append(
                                self._build_non_genuine(
                                    oid, season, round_number, circuit_id, ln, curr_att, prev_def,
                                    "RETIREMENT", ret_conf, "Defender stopped/retired before completing lap."
                                )
                            )
                        continue

                    p_def_curr = int(curr_def["position"])
                    if int(p_att_curr) >= p_def_curr:
                        continue  # Not ahead on lap ln

                    # Now d_att overtook d_def between lap ln-1 and lap ln!
                    # Filter huge multi-car jumps if pit stop occurred; only process direct or pit-affected pairs
                    oid = f"OVT-{season}-{round_number:02d}-L{ln:02d}-{d_att}-{d_def}"
                    if oid in seen_ids:
                        continue
                    seen_ids.add(oid)

                    # Classification rules (hierarchical, transparent)
                    next_att = by_drv_lap.get((d_att, ln + 1))
                    next_def = by_drv_lap.get((d_def, ln + 1))
                    att_pit = bool(
                        prev_att["is_pit_in_lap"]
                        or curr_att["is_pit_in_lap"]
                        or curr_att["is_pit_out_lap"]
                        or (next_att is not None and bool(next_att["is_pit_out_lap"]) and not bool(curr_att["is_pit_out_lap"]))
                    )
                    def_pit = bool(
                        prev_def["is_pit_in_lap"]
                        or curr_def["is_pit_in_lap"]
                        or curr_def["is_pit_out_lap"]
                        or (next_def is not None and bool(next_def["is_pit_out_lap"]) and not bool(curr_def["is_pit_out_lap"]))
                    )
                    status_codes = (
                        _track_status_codes(prev_att.get("track_status"))
                        | _track_status_codes(curr_att.get("track_status"))
                        | _track_status_codes(prev_def.get("track_status"))
                        | _track_status_codes(curr_def.get("track_status"))
                    )
                    is_sc = (ln in sc_laps) or bool(status_codes & {"4", "5", "6", "7"})
                    is_yellow = (not is_sc) and ((ln in yellow_laps) or ("2" in status_codes))

                    has_int = pd.notna(prev_att.get("interval_s")) and pd.notna(curr_att.get("interval_s"))
                    has_pace = pd.notna(prev_att.get("lap_time_ms")) and pd.notna(prev_def.get("lap_time_ms"))
                    pos_jump = abs(int(p_att_prev) - int(p_att_curr))

                    if att_pit or def_pit:
                        pit_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=True,
                            pos_jump_att=min(2, pos_jump),
                        )
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "PIT_CYCLE", pit_conf,
                                f"Pit cycle exchange (attacker_pit={att_pit}, defender_pit={def_pit})."
                            )
                        )
                        continue

                    if is_sc:
                        sc_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=bool((ln in sc_laps) or (status_codes & {"4", "5", "6", "7"})),
                            pos_jump_att=pos_jump,
                        )
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "SC_VSC_EXCHANGE", sc_conf,
                                "Position exchange occurred under SC/VSC/Red Flag track status or mass stoppage window."
                            )
                        )
                        continue

                    if is_yellow:
                        yl_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=True,
                            pos_jump_att=pos_jump,
                        )
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "YELLOW_FLAG_EXCHANGE", yl_conf,
                                "Position exchange occurred under yellow-flag track status on attacker or defender lap."
                            )
                        )
                        continue

                    # Position returned from prior lap's temporary exchange
                    if (ln - 1, d_def, d_att) in temp_pairs:
                        ret_sw_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=True,
                            pos_jump_att=pos_jump,
                        )
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "POSITION_RETURNED", ret_sw_conf,
                                "Position returned immediately after prior-lap temporary swap."
                            )
                        )
                        continue

                    # Check temporary exchange (immediate re-pass on ln + 1)
                    next_att = by_drv_lap.get((d_att, ln + 1))
                    next_def = by_drv_lap.get((d_def, ln + 1))
                    is_temp = False
                    if next_att is not None and next_def is not None:
                        if not next_att["is_pit_in_lap"] and not next_def["is_pit_in_lap"]:
                            if pd.notna(next_att.get("position")) and pd.notna(next_def.get("position")):
                                if int(next_att["position"]) > int(next_def["position"]):
                                    is_temp = True

                    if is_temp:
                        temp_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=False,
                            pos_jump_att=pos_jump,
                        )
                        temp_pairs.add((ln, d_att, d_def))
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "TEMPORARY_EXCHANGE", temp_conf,
                                "Position swapped back on the immediately following lap without pit intervention."
                            )
                        )
                        continue

                    # Unresolved classification when evidence is ambiguous (large multi-car jump w/o pit/SC/telemetry)
                    has_tel_pair = (d_att, ln) in tel_by_drv_lap and (d_def, ln) in tel_by_drv_lap
                    prev_gap_obs = prev_att.get("interval_s")
                    unambiguous_gap = pd.notna(prev_gap_obs) and float(prev_gap_obs) <= 4.5
                    if (pos_jump >= 4 and not has_tel_pair and not unambiguous_gap) or (not has_pace and not has_int and not has_tel_pair):
                        unres_conf = _compute_evidence_confidence(
                            has_telemetry_crossing=False,
                            has_interval_obs=has_int,
                            has_lap_pace_obs=has_pace,
                            has_rc_or_pit_corroboration=False,
                            pos_jump_att=pos_jump,
                            ambiguity_penalty=0.18,
                        )
                        overtakes_rows.append(
                            self._build_non_genuine(
                                oid, season, round_number, circuit_id, ln, curr_att, curr_def,
                                "UNRESOLVED", min(0.52, unres_conf),
                                "Ambiguous multi-position swap or missing interval/pace/telemetry evidence; abstained from genuine classification."
                            )
                        )
                        continue

                    # Genuine on-track pass! Build full Forensic Autopsy
                    matched_enc_id = _match_encounter_id(d_att, d_def, ln)
                    autopsy_row = self._build_genuine_with_autopsy(
                        oid, season, round_number, circuit_id, ln,
                        prev_att, curr_att, prev_def, curr_def,
                        tel_by_drv_lap, matcher,
                        encounter_id=matched_enc_id,
                    )
                    overtakes_rows.append(autopsy_row)

        if not overtakes_rows:
            self.duck.delete_rows("overtakes", "season=? AND round_number=?", [season, round_number])
            return 0
        df = pd.DataFrame(overtakes_rows)
        return self.duck.upsert_df(
            "overtakes",
            df,
            delete_where="season=? AND round_number=?",
            params=[season, round_number],
        )

    def _build_non_genuine(
        self,
        oid: str,
        season: int,
        round_number: int,
        circuit_id: str,
        ln: int,
        curr_att: pd.Series,
        curr_def: pd.Series,
        event_class: str,
        confidence: float,
        reason: str,
    ) -> Dict[str, Any]:
        att_age = int(curr_att["tyre_life"]) if pd.notna(curr_att.get("tyre_life")) else None
        def_age = int(curr_def["tyre_life"]) if pd.notna(curr_def.get("tyre_life")) else None
        tyre_age_delta = (def_age - att_age) if (att_age is not None and def_age is not None) else None
        return {
            "overtake_id": oid,
            "encounter_id": None,
            "season": season,
            "round_number": round_number,
            "circuit_id": circuit_id,
            "lap_number": ln,
            "event_time_s": float(curr_att["lap_start_time_s"]) if pd.notna(curr_att.get("lap_start_time_s")) else None,
            "attacker": str(curr_att["driver_code"]),
            "defender": str(curr_def["driver_code"]),
            "attacker_constructor": str(curr_att["constructor_id"]),
            "defender_constructor": str(curr_def["constructor_id"]),
            "new_position": int(curr_att["position"]),
            "event_class": event_class,
            "is_genuine_on_track": False,
            "confidence": confidence,
            "origin_corner": None,
            "completion_corner": None,
            "track_distance_m": None,
            "speed_delta_kmh": None,
            "closing_rate_sps": None,
            "attacker_compound": str(curr_att["compound"]) if pd.notna(curr_att.get("compound")) else "UNKNOWN",
            "defender_compound": str(curr_def["compound"]) if pd.notna(curr_def.get("compound")) else "UNKNOWN",
            "tyre_age_delta": tyre_age_delta,
            "drs_or_assist": None,
            "autopsy_json": json.dumps({"classification_reason": reason}),
        }

    def _build_genuine_with_autopsy(
        self,
        oid: str,
        season: int,
        round_number: int,
        circuit_id: str,
        ln: int,
        prev_att: pd.Series,
        curr_att: pd.Series,
        prev_def: pd.Series,
        curr_def: pd.Series,
        tel_by_drv_lap: Dict[Tuple[str, int], pd.DataFrame],
        matcher: Optional[GeospatialMapMatcher],
        encounter_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        att = str(curr_att["driver_code"])
        dfn = str(curr_def["driver_code"])

        att_age = int(curr_att["tyre_life"]) if pd.notna(curr_att.get("tyre_life")) else None
        def_age = int(curr_def["tyre_life"]) if pd.notna(curr_def.get("tyre_life")) else None
        tyre_age_delta = (def_age - att_age) if (att_age is not None and def_age is not None) else None

        pace_adv_s = None
        if pd.notna(prev_att.get("lap_time_ms")) and pd.notna(prev_def.get("lap_time_ms")):
            pace_adv_s = round((float(prev_def["lap_time_ms"]) - float(prev_att["lap_time_ms"])) / 1000.0, 3)

        event_time_s = float(curr_att["lap_start_time_s"]) if pd.notna(curr_att.get("lap_start_time_s")) else None
        origin_corner = None
        completion_corner = None
        track_dist = None
        speed_delta = None
        drs_assist: Optional[bool] = None
        has_telemetry_crossing = False
        origin_detection_method = "unavailable"
        autopsy_stages: List[Dict[str, Any]] = []

        t_att = tel_by_drv_lap.get((att, ln))
        t_def = tel_by_drv_lap.get((dfn, ln))
        if t_att is not None and t_def is not None and not t_att.empty and not t_def.empty:
            # Find where attacker and defender intersect in session_time_s / lap_dist_m
            common_t = t_att["session_time_s"].to_numpy(dtype=float)
            def_t = t_def["session_time_s"].to_numpy(dtype=float)
            def_d = pd.to_numeric(t_def["lap_dist_m"], errors="coerce").to_numpy(dtype=float)
            def_spd = pd.to_numeric(t_def["speed_kmh"], errors="coerce").to_numpy(dtype=float)
            att_d = pd.to_numeric(t_att["lap_dist_m"], errors="coerce").to_numpy(dtype=float)
            att_spd = pd.to_numeric(t_att["speed_kmh"], errors="coerce").to_numpy(dtype=float)

            ok_def_d = np.isfinite(def_t) & np.isfinite(def_d)
            ok_def_s = np.isfinite(def_t) & np.isfinite(def_spd)
            in_range = (common_t >= def_t[0]) & (common_t <= def_t[-1]) & np.isfinite(att_d)
            if in_range.sum() > 10 and ok_def_d.sum() >= 5:
                ct = common_t[in_range]
                ad = att_d[in_range]
                aspd = att_spd[in_range]
                pos_dt = np.searchsorted(def_t[ok_def_d], ct)
                dt_l = np.where(pos_dt > 0, ct - def_t[ok_def_d][np.clip(pos_dt - 1, 0, ok_def_d.sum() - 1)], np.inf)
                dt_r = np.where(pos_dt < ok_def_d.sum(), def_t[ok_def_d][np.clip(pos_dt, 0, ok_def_d.sum() - 1)] - ct, np.inf)
                gap_mask = np.minimum(dt_l, dt_r) <= 2.5
                dd = np.where(gap_mask, np.interp(ct, def_t[ok_def_d], def_d[ok_def_d], left=np.nan, right=np.nan), np.nan)
                dspd = np.where(gap_mask, np.interp(ct, def_t[ok_def_s], def_spd[ok_def_s], left=np.nan, right=np.nan), np.nan) if ok_def_s.sum() >= 5 else np.full(len(ct), np.nan)
                gap_m = ad - dd  # negative behind, becomes >= 0 at pass!
                cross_idx = np.where(np.isfinite(gap_m[:-1]) & np.isfinite(gap_m[1:]) & (gap_m[:-1] < 0) & (gap_m[1:] >= 0))[0]
                if len(cross_idx) > 0:
                    has_telemetry_crossing = True
                    idx = int(cross_idx[0]) + 1
                    event_time_s = round(float(ct[idx]), 2)
                    track_dist = round(float(ad[idx]), 1)
                    speed_delta = round(float(aspd[idx] - dspd[idx]), 1) if (np.isfinite(aspd[idx]) and np.isfinite(dspd[idx])) else None
                    if "drs" in t_att.columns:
                        drs_vals = pd.to_numeric(t_att["drs"], errors="coerce").to_numpy()[in_range]
                        drs_win = drs_vals[max(0, idx - 6): idx + 2]
                        if np.any(np.isfinite(drs_win)):
                            drs_assist = bool(np.any(drs_win[np.isfinite(drs_win)] >= 10))
                        else:
                            drs_assist = None
                    else:
                        drs_assist = None

                    # Non-circular detection of BOTH completion_corner and physical opportunity origin_corner!
                    onset_idx = max(0, idx - 12)
                    if matcher is not None:
                        att_x = t_att["x"].to_numpy()[in_range] if "x" in t_att.columns else None
                        att_y = t_att["y"].to_numpy()[in_range] if "y" in t_att.columns else None
                        px = float(att_x[idx]) if att_x is not None and not np.isnan(att_x[idx]) else None
                        py = float(att_y[idx]) if att_y is not None and not np.isnan(att_y[idx]) else None
                        m_comp = matcher.match_point(x=px, y=py, lap_distance_m=track_dist)
                        # Use corner_number (leaves straight-segment passes >260m from apex as None)
                        completion_corner = m_comp.get("corner_number")

                        # Detect onset of sustained closing run (>=2 consecutive closing samples)
                        if idx >= 6:
                            w_start = max(0, idx - 45)
                            g_win = gap_m[w_start : idx + 1]
                            t_win = ct[w_start : idx + 1]
                            s_win = (aspd - dspd)[w_start : idx + 1]
                            if np.isfinite(g_win).sum() >= 6:
                                dt_w = np.maximum(0.05, np.diff(t_win, prepend=t_win[0] - 0.5))
                                closing_mps = np.diff(g_win, prepend=g_win[0]) / dt_w
                                argmin_rel = int(np.nanargmin(g_win))
                                onset_rel: Optional[int] = None
                                consec = 0
                                for k in range(argmin_rel, len(g_win)):
                                    c_ok = np.isfinite(closing_mps[k]) and closing_mps[k] >= 0.8
                                    s_ok = np.isfinite(s_win[k]) and s_win[k] >= 3.0
                                    if c_ok or s_ok:
                                        consec += 1
                                        if consec >= 2:
                                            onset_rel = k - 1
                                            break
                                    else:
                                        consec = 0
                                if onset_rel is not None:
                                    onset_idx = w_start + onset_rel
                                    ox = float(att_x[onset_idx]) if att_x is not None and not np.isnan(att_x[onset_idx]) else None
                                    oy = float(att_y[onset_idx]) if att_y is not None and not np.isnan(att_y[onset_idx]) else None
                                    m_orig = matcher.match_point(x=ox, y=oy, lap_distance_m=float(ad[onset_idx]))
                                    origin_corner = m_orig.get("corner_number")
                                    origin_detection_method = "telemetry_gap_closing_onset"

                    # Trace speed advantage at actual onset_idx vs pass
                    onset_spd_delta = (
                        round(float(aspd[onset_idx] - dspd[onset_idx]), 1)
                        if (np.isfinite(aspd[onset_idx]) and np.isfinite(dspd[onset_idx]))
                        else 0.0
                    )
                    spd_txt = f"{speed_delta:+.1f} km/h" if speed_delta is not None else "unavailable"
                    tyre_txt = f"{tyre_age_delta:+d} laps" if tyre_age_delta is not None else "unavailable"
                    drs_txt = str(drs_assist) if drs_assist is not None else "unavailable"
                    autopsy_stages = [
                        {
                            "stage": "OPPORTUNITY_ORIGIN",
                            "corner": origin_corner,
                            "time_s": round(float(ct[onset_idx]), 2),
                            "detail": f"Telemetry-detected closing onset ({origin_detection_method}): speed delta {onset_spd_delta:+.1f} km/h; prior lap delta: {pace_adv_s or 0.0:+.3f}s.",
                        },
                        {
                            "stage": "CLOSING_PHASE",
                            "corner": origin_corner,
                            "time_s": round(float(ct[max(0, idx - 4)]), 2),
                            "detail": f"Overtaking assistance active: {drs_txt}; tyre age delta (DEF-ATT): {tyre_txt}.",
                        },
                        {
                            "stage": "PASS_COMPLETION",
                            "corner": completion_corner,
                            "time_s": event_time_s,
                            "detail": f"Trajectory crossover at {track_dist:.0f}m with speed differential {spd_txt}.",
                        },
                    ]

        pos_jump_att = abs(int(prev_att["position"]) - int(curr_att["position"])) if pd.notna(prev_att.get("position")) and pd.notna(curr_att.get("position")) else 1
        confidence = _compute_evidence_confidence(
            has_telemetry_crossing=has_telemetry_crossing,
            has_interval_obs=pd.notna(prev_att.get("interval_s")) and pd.notna(curr_att.get("interval_s")),
            has_lap_pace_obs=pace_adv_s is not None,
            has_rc_or_pit_corroboration=False,
            pos_jump_att=pos_jump_att,
        )

        if not autopsy_stages:
            tyre_txt_fb = f"{tyre_age_delta:+d} laps" if tyre_age_delta is not None else "unavailable"
            autopsy_stages = [
                {
                    "stage": "LAP_COMPARISON",
                    "corner": None,
                    "time_s": event_time_s,
                    "detail": f"Observed position swap between lap {ln-1} and {ln}; prior lap pace delta: {pace_adv_s or 0.0:+.3f}s; tyre delta: {tyre_txt_fb}.",
                }
            ]

        alt_explanations = [
            "ERS battery deployment/clipping differences cannot be directly observed from public telemetry channels.",
            "Defender tyre thermal state or fuel-saving lift-and-coast may contribute alongside raw pace delta.",
        ]

        evidence_tier = (
            "CORROBORATED"
            if (has_telemetry_crossing or (pd.notna(prev_att.get("interval_s")) and pd.notna(curr_att.get("interval_s")) and pace_adv_s is not None and pos_jump_att <= 2))
            else "PROBABLE"
        )
        return {
            "overtake_id": oid,
            "encounter_id": encounter_id,
            "season": season,
            "round_number": round_number,
            "circuit_id": circuit_id,
            "lap_number": ln,
            "event_time_s": event_time_s,
            "attacker": att,
            "defender": dfn,
            "attacker_constructor": str(curr_att["constructor_id"]),
            "defender_constructor": str(curr_def["constructor_id"]),
            "new_position": int(curr_att["position"]),
            "event_class": "GENUINE_ON_TRACK",
            "is_genuine_on_track": True,
            "confidence": confidence,
            "origin_corner": origin_corner,
            "completion_corner": completion_corner,
            "track_distance_m": track_dist,
            "speed_delta_kmh": speed_delta,
            "closing_rate_sps": pace_adv_s,
            "attacker_compound": str(curr_att["compound"]) if pd.notna(curr_att.get("compound")) else "UNKNOWN",
            "defender_compound": str(curr_def["compound"]) if pd.notna(curr_def.get("compound")) else "UNKNOWN",
            "tyre_age_delta": tyre_age_delta,
            "drs_or_assist": drs_assist,
            "autopsy_json": json.dumps(
                {
                    "evidence_tier": evidence_tier,
                    "confidence_type": "HEURISTIC_EVIDENCE_SCORE",
                    "confidence_is_calibrated": False,
                    "origin_detection_method": origin_detection_method,
                    "stages": autopsy_stages,
                    "closing_rate_unit": "s_per_lap",
                    "prior_lap_pace_delta_s": pace_adv_s,
                    "tyre_age_delta_laps": tyre_age_delta,
                    "alternative_explanations": alt_explanations,
                    "telemetry_verified": bool(has_telemetry_crossing),
                }
            ),
        }

    def get_autopsy(self, overtake_id: str) -> Dict[str, Any]:
        rows = self.duck.query("SELECT * FROM overtakes WHERE overtake_id = ?", [overtake_id])
        if not rows:
            return {"found": False}
        ov = rows[0]
        ov["autopsy"] = json.loads(ov.pop("autopsy_json") or "{}")

        # Fetch +-1 lap telemetry trace if available
        season, rnd, ln = ov["season"], ov["round_number"], ov["lap_number"]
        att, dfn = ov["attacker"], ov["defender"]
        tel_comparison = []
        if self.duck.telemetry_path(season, rnd, "R").exists():
            df = self.duck.query_telemetry_parquet(
                season,
                rnd,
                "R",
                sql_where="driver_code IN (?, ?) AND lap_number BETWEEN ? AND ?",
                params=[att, dfn, max(1, ln - 1), ln],
            )
            if not df.empty:
                for drv, grp in df.groupby("driver_code"):
                    g = grp.sort_values("session_time_s")
                    step = max(1, len(g) // 160)
                    g = g.iloc[::step]
                    tel_comparison.append(
                        {
                            "driver_code": str(drv),
                            "session_time_s": [round(float(v), 2) for v in g["session_time_s"]],
                            "speed_kmh": [round(float(v), 1) if pd.notna(v) else None for v in g["speed_kmh"]],
                            "throttle_pct": [round(float(v), 1) if pd.notna(v) else None for v in g["throttle_pct"]],
                            "brake": [int(bool(v)) if pd.notna(v) else None for v in g["brake"]],
                            "gear": [int(v) if pd.notna(v) else None for v in g["gear"]],
                            "x": [round(float(v), 1) if pd.notna(v) else None for v in g["x"]],
                            "y": [round(float(v), 1) if pd.notna(v) else None for v in g["y"]],
                        }
                    )

        circuit = self.sqlite.get_circuit(ov["circuit_id"])
        return {"found": True, "overtake": ov, "telemetry": tel_comparison, "circuit": circuit}
