from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from apex.db.duck_store import DuckStore, validate_session_code

# Routine race-control traffic that should not crowd the key-moment rail.
EXCLUDED_ROUTINE_FLAGS = frozenset({"BLUE", "CLEAR"})
# A pit-lane duration above this is treated as a stoppage/suspension artifact
# (for example a red flag) rather than a comparable pit stop.
MAX_COMPARABLE_PIT_DURATION_MS = 300_000.0
DEFAULT_CONTEXT_WINDOW_S = 60.0
DEFAULT_MAX_CONTEXT = 4

KIND_SORT_ORDER = {"flag": 0, "safety_car": 1, "pit": 2, "overtake": 3}


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _int(value: Any) -> Optional[int]:
    num = _num(value)
    return int(num) if num is not None else None


def _text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    out = str(value).strip()
    return out or None


def _flag(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return bool(value)


def _unknown_motive(note: str) -> Dict[str, Any]:
    """Every motive is explicitly unknown unless a source records one."""
    return {"label": "Unknown", "status": "unknown", "inferred": False, "note": note}


def _track_status_codes(value: Any) -> set[str]:
    text = _text(value)
    if not text:
        return set()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return {ch for ch in text if ch.isdigit()}


def _is_routine_race_control(row: Dict[str, Any]) -> bool:
    flag = (_text(row.get("flag")) or "").upper()
    return flag in EXCLUDED_ROUTINE_FLAGS


class KeyMomentsEngine:
    """Builds an evidence-only rail of recorded race key moments.

    Only rows that exist in the analytical store are surfaced: genuine on-track
    overtakes, recorded pit-in laps with their compounds/duration, and notable
    race-control flags / safety-car messages. Motives are never inferred.
    Nearby race-control context is attached only when an observed message falls
    inside a small time window around the moment.
    """

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def get_key_moments(
        self,
        season: int,
        round_number: int,
        session_code: str = "R",
        context_window_s: float = DEFAULT_CONTEXT_WINDOW_S,
        max_context: int = DEFAULT_MAX_CONTEXT,
    ) -> Dict[str, Any]:
        session_code = validate_session_code(session_code)
        races = self.duck.query(
            "SELECT * FROM races WHERE season=? AND round_number=?",
            [season, round_number],
        )
        race = races[0] if races else None
        if race is None:
            return {
                "race": None,
                "season": season,
                "round_number": round_number,
                "session_code": session_code,
                "moments": [],
                "counts": {"total": 0},
            }

        laps = self.duck.query(
            """
            SELECT driver_code, lap_number, position, compound, tyre_life, stint,
                   is_pit_in_lap, is_pit_out_lap, pit_duration_ms, track_status,
                   lap_start_time_s, lap_time_ms
            FROM laps
            WHERE season=? AND round_number=? AND session_code=?
            ORDER BY lap_number ASC, position ASC
            """,
            [season, round_number, session_code],
        )
        rc_rows = self.duck.query(
            """
            SELECT event_time_s, utc_time, lap_number, category, flag, scope, sector,
                   driver_number, message, source
            FROM race_control
            WHERE season=? AND round_number=? AND session_code=?
            ORDER BY event_time_s NULLS LAST, lap_number NULLS LAST
            """,
            [season, round_number, session_code],
        )
        if session_code == "R":
            ovt_cols = {r.get("name") for r in self.duck.query("PRAGMA table_info('overtakes')")}
            if "session_code" in ovt_cols:
                overtake_rows = self.duck.query(
                    """
                    SELECT overtake_id, lap_number, event_time_s, attacker, defender,
                           new_position, event_class, is_genuine_on_track, confidence,
                           origin_corner, completion_corner, attacker_compound,
                           defender_compound, tyre_age_delta, drs_or_assist
                    FROM overtakes
                    WHERE season=? AND round_number=? AND session_code='R'
                    ORDER BY event_time_s NULLS LAST, lap_number ASC
                    """,
                    [season, round_number],
                )
            else:
                overtake_rows = self.duck.query(
                    """
                    SELECT overtake_id, lap_number, event_time_s, attacker, defender,
                           new_position, event_class, is_genuine_on_track, confidence,
                           origin_corner, completion_corner, attacker_compound,
                           defender_compound, tyre_age_delta, drs_or_assist
                    FROM overtakes
                    WHERE season=? AND round_number=?
                    ORDER BY event_time_s NULLS LAST, lap_number ASC
                    """,
                    [season, round_number],
                )
        else:
            # Never leak Race overtakes into Qualifying/Sprint/Practice timelines (B23)
            overtake_rows = []

        # Detect red-flag stoppage laps from race_control or mass extreme pit durations (>=5 cars >300s)
        red_flag_laps: set[int] = set()
        for r_rc in rc_rows:
            msg_up = (_text(r_rc.get("message")) or "").upper()
            flg_up = (_text(r_rc.get("flag")) or "").upper()
            if "CHEQUERED" in msg_up or "CHECKERED" in msg_up:
                continue
            if ("RED FLAG" in msg_up or flg_up == "RED") and _int(r_rc.get("lap_number")) is not None:
                red_flag_laps.add(int(_int(r_rc.get("lap_number")) or 0))
        long_pit_cars: Dict[int, set[str]] = {}
        for l_row in laps:
            dur = _num(l_row.get("pit_duration_ms"))
            ln_l = _int(l_row.get("lap_number"))
            drv_l = (_text(l_row.get("driver_code")) or "").upper()
            if dur is not None and dur > MAX_COMPARABLE_PIT_DURATION_MS and ln_l is not None and drv_l:
                long_pit_cars.setdefault(ln_l, set()).add(drv_l)
        for ln_rf, cars_rf in long_pit_cars.items():
            if len(cars_rf) >= 5:
                red_flag_laps.add(ln_rf)

        min_t, max_t = self._lap_timeline(laps)
        has_telemetry = self.duck.telemetry_path(season, round_number, session_code).exists()
        replay_available = bool(laps) and min_t is not None or has_telemetry
        has_any_events = bool(laps) or bool(rc_rows) or bool(overtake_rows) or has_telemetry

        def seek_fields(event_time: Optional[float], seekable_override: Optional[bool] = None) -> Dict[str, Any]:
            if event_time is None or not replay_available or min_t is None or max_t is None:
                return {
                    "seekable": False,
                    "seek_time_s": None,
                    "seek_note": "No replay timeline is recorded for this moment.",
                }
            if event_time < min_t - 0.5 or event_time > max_t + 0.5:
                return {
                    "seekable": False,
                    "seek_time_s": None,
                    "seek_note": "Moment falls outside the recorded replay timeline.",
                }
            if seekable_override is False:
                return {
                    "seekable": False,
                    "seek_time_s": None,
                    "seek_note": "Replay frames are not available for this moment.",
                }
            return {
                "seekable": True,
                "seek_time_s": round(min(max(event_time, min_t), max_t), 2),
                "seek_note": None,
            }

        def nearby_context(
            event_time: Optional[float],
            exclude_index: Optional[int] = None,
            window_s: float = context_window_s,
            limit: int = max_context,
        ) -> Dict[str, Any]:
            entries: List[Tuple[float, int, float, Dict[str, Any]]] = []
            if event_time is not None and limit > 0:
                for idx, row in enumerate(rc_rows):
                    if idx == exclude_index or _is_routine_race_control(row):
                        continue
                    rc_time = _num(row.get("event_time_s"))
                    if rc_time is None:
                        continue
                    delta = rc_time - event_time
                    if abs(delta) <= window_s + 1e-9:
                        entries.append((abs(delta), idx, delta, row))
            entries.sort(key=lambda item: (item[0], item[1]))
            selected = entries[:limit]
            selected.sort(key=lambda item: (item[2], item[1]))
            context = []
            for _, _, delta, row in selected:
                rc_time = _num(row.get("event_time_s"))
                relation = "same_time" if abs(delta) <= 0.05 else ("before" if delta < 0 else "after")
                context.append(
                    {
                        "event_time_s": round(rc_time, 2) if rc_time is not None else None,
                        "lap_number": _int(row.get("lap_number")),
                        "category": _text(row.get("category")),
                        "flag": _text(row.get("flag")),
                        "scope": _text(row.get("scope")),
                        "sector": _int(row.get("sector")),
                        "driver_number": _int(row.get("driver_number")),
                        "message": _text(row.get("message")) or "",
                        "delta_s": round(delta, 2),
                        "relation": relation,
                    }
                )
            return {
                "window_s": window_s,
                "observed_count": len(entries),
                "omitted_count": max(0, len(entries) - len(context)),
                "race_control": context,
            }

        moments: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()

        def unique_id(base: str) -> str:
            candidate = base
            suffix = 2
            while candidate in seen_ids:
                candidate = f"{base}-{suffix}"
                suffix += 1
            seen_ids.add(candidate)
            return candidate

        # --- Recorded genuine on-track overtakes -----------------------------
        excluded_non_genuine = 0
        excluded_missing_time = 0
        for row in overtake_rows:
            event_time = _num(row.get("event_time_s"))
            is_genuine = _flag(row.get("is_genuine_on_track"))
            if is_genuine is not True:
                excluded_non_genuine += 1
                continue
            if event_time is None:
                excluded_missing_time += 1
                continue
            attacker = (_text(row.get("attacker")) or "").upper() or None
            defender = (_text(row.get("defender")) or "").upper() or None
            new_position = _int(row.get("new_position"))
            lap_number = _int(row.get("lap_number"))
            attacker_compound = (_text(row.get("attacker_compound")) or "").upper() or None
            defender_compound = (_text(row.get("defender_compound")) or "").upper() or None
            drs_or_assist = _flag(row.get("drs_or_assist"))
            facts = {
                "attacker": attacker,
                "defender": defender,
                "new_position": new_position,
                "attacker_compound": attacker_compound,
                "defender_compound": defender_compound,
                "tyre_age_delta": _int(row.get("tyre_age_delta")),
                "drs_or_assist": drs_or_assist,
                "origin_corner": _int(row.get("origin_corner")),
                "completion_corner": _int(row.get("completion_corner")),
                "confidence": _num(row.get("confidence")),
                "event_class": _text(row.get("event_class")),
            }
            title = (
                f"{attacker or 'Unknown'} passes {defender or 'Unknown'}"
                + (f" for P{new_position}" if new_position is not None else "")
            )
            summary = (
                f"Lap {lap_number}: {attacker or 'Unknown'} recorded on track ahead of "
                f"{defender or 'Unknown'}"
                + (f" for P{new_position}" if new_position is not None else "")
                + (". DRS/assist flagged in the recorded event." if drs_or_assist else ".")
            )
            moment_id = unique_id(_text(row.get("overtake_id")) or f"overtake-{season}-{round_number:02d}-{len(moments):03d}")
            moments.append(
                {
                    "id": moment_id,
                    "kind": "overtake",
                    "event_time_s": round(event_time, 2),
                    "lap_number": lap_number,
                    "driver_code": attacker,
                    "title": title,
                    "summary": summary,
                    "facts": facts,
                    "motive": _unknown_motive(
                        "Recorded pass only; why the pass happened is not recorded and is not inferred."
                    ),
                    "context": nearby_context(event_time),
                    "provenance": "recorded_overtake",
                    **seek_fields(event_time),
                }
            )

        # --- Recorded pit-in laps -------------------------------------------
        pit_lap_lookup: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for row in laps:
            driver = (_text(row.get("driver_code")) or "").upper()
            lap_number = _int(row.get("lap_number"))
            if driver and lap_number is not None:
                pit_lap_lookup.setdefault((driver, lap_number), row)

        excluded_ambiguous_lap1_pits = 0
        for row in laps:
            if _flag(row.get("is_pit_in_lap")) is not True:
                continue
            driver = (_text(row.get("driver_code")) or "").upper()
            lap_number = _int(row.get("lap_number"))
            if not driver or lap_number is None:
                continue
            raw_duration_ms = _num(row.get("pit_duration_ms"))
            # Lap-1 pit-in flags without a recorded duration are ambiguous
            # (grid/start artifacts in some feeds), so they are not key moments.
            if lap_number == 1 and raw_duration_ms is None:
                excluded_ambiguous_lap1_pits += 1
                continue

            lap_start = _num(row.get("lap_start_time_s"))
            lap_time_ms = _num(row.get("lap_time_ms"))
            next_row = pit_lap_lookup.get((driver, lap_number + 1))
            next_start = _num(next_row.get("lap_start_time_s")) if next_row else None

            in_lap_end: Optional[float]
            if lap_start is not None and lap_time_ms is not None and lap_time_ms > 0:
                in_lap_end = lap_start + lap_time_ms / 1000.0
            elif next_start is not None:
                in_lap_end = next_start
            else:
                in_lap_end = lap_start

            if raw_duration_ms is None:
                duration_status = "not_recorded"
                duration_s = None
            elif raw_duration_ms <= 0 or raw_duration_ms > MAX_COMPARABLE_PIT_DURATION_MS:
                duration_status = "excluded_outlier"
                duration_s = None
            else:
                duration_status = "observed"
                duration_s = round(raw_duration_ms / 1000.0, 2)

            event_time: Optional[float]
            if in_lap_end is None:
                event_time = lap_start
                event_time_basis = "in_lap_start"
            elif duration_s is not None:
                event_time = in_lap_end - duration_s
                if lap_start is not None and event_time < lap_start:
                    event_time = lap_start
                    event_time_basis = "in_lap_start_clamped"
                else:
                    event_time_basis = "in_lap_end_minus_recorded_pit_duration"
            else:
                event_time = in_lap_end
                event_time_basis = "in_lap_end"

            # Detect OpenF1 pit-in lap compound/stint/tyre_life shift (fixes fake HARD -> HARD transitions)
            prev_row = pit_lap_lookup.get((driver, lap_number - 1))
            cur_stint = _int(row.get("stint"))
            cur_tyre_life = _int(row.get("tyre_life"))
            prev_stint = _int(prev_row.get("stint")) if prev_row is not None else None
            prev_tyre_life = _int(prev_row.get("tyre_life")) if prev_row is not None else None
            openf1_stint_shifted = bool(
                prev_row is not None
                and (
                    (prev_stint is not None and cur_stint is not None and prev_stint != cur_stint)
                    or (cur_tyre_life == 1 and prev_tyre_life is not None and prev_tyre_life > 1)
                )
            )
            if openf1_stint_shifted and prev_row is not None:
                compound = (_text(prev_row.get("compound")) or "").upper() or None
                compound_after = (_text(row.get("compound")) or "").upper() or None
                tyre_age_laps = prev_tyre_life
                stint = prev_stint
            else:
                compound = (_text(row.get("compound")) or "").upper() or None
                compound_after = None
                if next_row is not None:
                    compound_after = (_text(next_row.get("compound")) or "").upper() or None
                tyre_age_laps = cur_tyre_life
                stint = cur_stint

            position = _int(row.get("position"))
            status_codes = _track_status_codes(row.get("track_status"))
            in_lap_flags = [
                label
                for codes, label in [
                    ({"2"}, "Yellow flag"),
                    ({"4"}, "Safety car"),
                    ({"6", "7"}, "Virtual safety car"),
                    ({"5"}, "Red flag"),
                ]
                if status_codes & codes
            ]
            if lap_number in red_flag_laps and "Red flag" not in in_lap_flags:
                in_lap_flags.append("Red flag / stoppage")
            facts = {
                "driver_code": driver,
                "lap_number": lap_number,
                "position": position,
                "compound": compound,
                "compound_after": compound_after,
                "tyre_age_laps": tyre_age_laps,
                "in_lap_flags": in_lap_flags,
                "stint": stint,
                "pit_duration_ms": raw_duration_ms,
                "duration_s": duration_s,
                "duration_status": duration_status,
                "event_time_basis": event_time_basis,
                "in_lap_start_s": round(lap_start, 2) if lap_start is not None else None,
                "in_lap_end_s": round(in_lap_end, 2) if in_lap_end is not None else None,
                "next_lap_start_s": round(next_start, 2) if next_start is not None else None,
            }
            if duration_status == "observed":
                duration_text = f"{duration_s:.1f}s"
            elif duration_status == "excluded_outlier":
                duration_text = "recorded duration excluded as non-comparable"
            else:
                duration_text = "pit duration not recorded"
            compound_text = f"{compound or 'compound unknown'} → {compound_after or 'next compound not recorded'}"
            title = f"Pit stop — {driver}"
            summary = f"Lap {lap_number} pit-in: {compound_text}; {duration_text}."
            moment_id = unique_id(f"pit-{season}-{round_number:02d}-{driver}-L{lap_number}")
            moments.append(
                {
                    "id": moment_id,
                    "kind": "pit",
                    "event_time_s": round(event_time, 2) if event_time is not None else None,
                    "lap_number": lap_number,
                    "driver_code": driver,
                    "title": title,
                    "summary": summary,
                    "facts": facts,
                    "motive": _unknown_motive(
                        "Pit-in lap is recorded; the reason for stopping (strategy, damage, penalty, etc.) is not recorded and is not inferred."
                    ),
                    "context": nearby_context(event_time),
                    "provenance": "recorded_lap_pit_in",
                    **seek_fields(event_time),
                }
            )

        # --- Notable race-control flags and safety-car messages -------------
        excluded_routine_rc = 0
        excluded_pre_race_rc = 0
        for idx, row in enumerate(rc_rows):
            event_time = _num(row.get("event_time_s"))
            if event_time is None:
                excluded_routine_rc += 1
                continue
            category = (_text(row.get("category")) or "")
            rc_flag = (_text(row.get("flag")) or "").upper() or None
            message = _text(row.get("message")) or ""
            notable_flag = rc_flag is not None and rc_flag not in EXCLUDED_ROUTINE_FLAGS
            is_safety_car = category.lower() == "safetycar"
            if not notable_flag and not is_safety_car:
                excluded_routine_rc += 1
                continue
            if min_t is not None and event_time < min_t - 1.0:
                excluded_pre_race_rc += 1
                continue
            kind = "flag" if notable_flag else "safety_car"
            lap_number = _int(row.get("lap_number"))
            facts = {
                "category": category or None,
                "flag": rc_flag,
                "scope": _text(row.get("scope")),
                "sector": _int(row.get("sector")),
                "driver_number": _int(row.get("driver_number")),
                "message": message,
                "utc_time": _text(row.get("utc_time")),
                "source": _text(row.get("source")),
                "event_time_basis": "race_control_event_time",
            }
            if kind == "flag":
                title = f"{rc_flag.title()} flag"
                summary = f"Lap {lap_number if lap_number is not None else '?'}: {message or title}."
                provenance = "recorded_race_control_flag"
                motive_note = "Flag is recorded in race control; the reason for it is not inferred."
            else:
                title = message or "Safety car message"
                summary = f"Lap {lap_number if lap_number is not None else '?'}: {message or 'Safety car message recorded'}."
                provenance = "recorded_race_control_safety_car"
                motive_note = "Safety-car message is recorded in race control; the underlying cause is not inferred."
            moment_id = unique_id(f"rc-{season}-{round_number:02d}-{idx:04d}")
            moments.append(
                {
                    "id": moment_id,
                    "kind": kind,
                    "event_time_s": round(event_time, 2),
                    "lap_number": lap_number,
                    "driver_code": None,
                    "title": title,
                    "summary": summary,
                    "facts": facts,
                    "motive": _unknown_motive(motive_note),
                    "context": nearby_context(event_time, exclude_index=idx),
                    "provenance": provenance,
                    **seek_fields(event_time),
                }
            )

        moments.sort(
            key=lambda m: (
                m["event_time_s"] is None,
                m["event_time_s"] if m["event_time_s"] is not None else 0.0,
                KIND_SORT_ORDER.get(m["kind"], 9),
                m["id"],
            )
        )

        counts = {
            "total": len(moments),
            "overtakes": sum(1 for m in moments if m["kind"] == "overtake"),
            "pit_stops": sum(1 for m in moments if m["kind"] == "pit"),
            "flags": sum(1 for m in moments if m["kind"] == "flag"),
            "safety_car": sum(1 for m in moments if m["kind"] == "safety_car"),
            "excluded_non_genuine_overtakes": excluded_non_genuine,
            "excluded_overtakes_without_time": excluded_missing_time,
            "excluded_ambiguous_lap1_pits": excluded_ambiguous_lap1_pits,
            "excluded_routine_race_control": excluded_routine_rc,
            "excluded_pre_race_race_control": excluded_pre_race_rc,
        }

        return {
            "race": race,
            "season": season,
            "round_number": round_number,
            "session_code": session_code,
            "supported": has_any_events,
            "abstained": not has_any_events,
            "min_time_s": round(min_t, 1) if min_t is not None else None,
            "max_time_s": round(max_t, 1) if max_t is not None else None,
            "has_telemetry": has_telemetry,
            "replay_available": replay_available,
            "context_window_s": context_window_s,
            "counts": counts,
            "moments": moments,
        }

    @staticmethod
    def _lap_timeline(laps: List[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float]]:
        starts: List[float] = []
        ends: List[float] = []
        for row in laps:
            start = _num(row.get("lap_start_time_s"))
            if start is None:
                continue
            starts.append(start)
            lap_time_ms = _num(row.get("lap_time_ms"))
            if lap_time_ms is not None and lap_time_ms > 0:
                ends.append(start + lap_time_ms / 1000.0)
            else:
                ends.append(start + 90.0)
        if not starts:
            return None, None
        return min(starts), max(ends)
