from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.map_matching import GeospatialMapMatcher


class IncidentIntelligenceEngine:
    """Generalisable incident classification and exposure-adjusted risk analytics."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def process_race(
        self, season: int, round_number: int, circuit_id: str, tel_df: Optional[pd.DataFrame] = None
    ) -> int:
        rc = self.duck.query_df(
            """
            SELECT event_time_s, lap_number, category, flag, scope, sector, driver_number, message
            FROM race_control
            WHERE season=? AND round_number=? AND session_code='R'
            ORDER BY event_time_s NULLS LAST, lap_number NULLS LAST
            """,
            [season, round_number],
        )
        results = self.duck.query_df(
            """
            SELECT driver_code, driver_number, constructor_id, status, laps_completed
            FROM session_results
            WHERE season=? AND round_number=? AND session_code='R'
            """,
            [season, round_number],
        )
        weather = self.duck.query_df(
            "SELECT event_time_s, rainfall FROM weather WHERE season=? AND round_number=? AND session_code='R'",
            [season, round_number],
        )
        laps_df = self.duck.query_df(
            "SELECT MAX(lap_number) AS max_lap FROM laps WHERE season=? AND round_number=? AND session_code='R'",
            [season, round_number],
        )
        max_lap = int(laps_df["max_lap"].iloc[0]) if not laps_df.empty and pd.notna(laps_df["max_lap"].iloc[0]) else 55

        num_to_drv: Dict[int, Dict[str, str]] = {}
        for _, r in results.iterrows():
            if pd.notna(r.get("driver_number")):
                num_to_drv[int(r["driver_number"])] = {
                    "code": str(r["driver_code"]),
                    "constructor": str(r["constructor_id"]),
                }

        circuit = self.sqlite.get_circuit(circuit_id)
        matcher = GeospatialMapMatcher(circuit) if circuit and circuit.get("corners") else None

        def _weather_at(ts: Optional[float]) -> str:
            if weather.empty or ts is None:
                return "UNKNOWN"
            sub = weather[weather["event_time_s"] <= ts]
            if sub.empty:
                return "DRY"
            return "WET" if bool(sub.iloc[-1]["rainfall"]) else "DRY"

        def _race_phase(lap: Optional[int]) -> str:
            if lap is None:
                return "UNKNOWN"
            if lap <= 2:
                return "OPENING_LAPS"
            if lap >= max(10, int(max_lap * 0.78)):
                return "LATE_RACE"
            return "MID_RACE"

        incidents: List[Dict[str, Any]] = []
        seen_keys: set[tuple[Any, ...]] = set()
        seen_no_lap_ts: Dict[tuple[str, str], List[float]] = {}

        def _is_chequered(up_msg: str, flg: str) -> bool:
            return "CHEQUERED" in up_msg or "CHECKERED" in up_msg or flg in ("CHEQUERED", "CHECKERED")

        # 1. Classify Race Control incident messages
        if not rc.empty:
            for idx, r in rc.iterrows():
                msg = str(r.get("message") or "")
                up = msg.upper()
                flag = str(r.get("flag") or "").upper()
                cat = str(r.get("category") or "").upper()

                # Routine end-of-race chequered flag must NEVER be classified as RED_FLAG_INCIDENT
                if _is_chequered(up, flag):
                    continue

                # Skip routine DRS / green / track-limits info unless collision/spin/stopped/sc/red
                inc_type = None
                severity = "LOW"
                trig_sc = False
                trig_vsc = False
                trig_red = False

                is_sc_routine = any(
                    phrase in up
                    for phrase in (
                        "ALL CARS MAY OVERTAKE",
                        "OVERTAKE THE SAFETY CAR",
                        "SAFETY CAR IN THIS LAP",
                        "SAFETY CAR ENDING",
                        "WILL BE DEPLOYED",
                        "SAFETY CAR WITHDRAWN",
                        "THROUGH THE PIT LANE",
                    )
                )

                if "RED FLAG" in up or flag == "RED":
                    inc_type = "RED_FLAG_INCIDENT"
                    severity = "CRITICAL"
                    trig_red = True
                elif "VIRTUAL SAFETY CAR DEPLOYED" in up or (
                    "VIRTUAL SAFETY CAR" in up and "ENDING" not in up and "FINISH" not in up
                ) or ("VSC" in up and "DEPLOYED" in up):
                    inc_type = "VSC_TRIGGER"
                    severity = "MEDIUM"
                    trig_vsc = True
                elif "SAFETY CAR DEPLOYED" in up or (
                    "SAFETY CAR" in up and "VIRTUAL" not in up and not is_sc_routine
                ):
                    inc_type = "SAFETY_CAR_TRIGGER"
                    severity = "HIGH"
                    trig_sc = True
                elif "COLLISION" in up or "CAUSING A COLLISION" in up or "CONTACT" in up:
                    inc_type = "COLLISION"
                    severity = "HIGH"
                elif "SPUN" in up or "OFF TRACK" in up or "STOPPED" in up or "CRASH" in up or "BARRIER" in up:
                    inc_type = "CRASH_OR_BARRIER" if ("CRASH" in up or "BARRIER" in up) else ("STOPPED_CAR" if "STOPPED" in up else "SPIN_OR_OFF_TRACK")
                    severity = "HIGH" if "CRASH" in up or "BARRIER" in up else "MEDIUM"
                elif "UNSAFE RELEASE" in up or "UNSAFE REJOIN" in up or "REJOIN" in up:
                    inc_type = "UNSAFE_REJOIN_OR_RELEASE"
                    severity = "MEDIUM"

                if inc_type is None:
                    continue

                # Extract car numbers mentioned in message e.g. "CAR 44 (HAM)" or "CARS 1 AND 16"
                car_nums = [int(x) for x in re.findall(r"\bCAR(?:S)?\s+(\d{1,2})\b", up)]
                if not car_nums and pd.notna(r.get("driver_number")):
                    car_nums = [int(r["driver_number"])]
                if not car_nums:
                    car_nums = [0]

                lap_n = int(r["lap_number"]) if pd.notna(r.get("lap_number")) else None
                ts = float(r["event_time_s"]) if pd.notna(r.get("event_time_s")) else None

                # Extract turn number if explicitly stated in FIA message
                turn_match = re.search(r"\bTURN\s+(\d{1,2})\b", up)
                corner_num = int(turn_match.group(1)) if turn_match else None

                for cnum_drv in car_nums[:2]:
                    d_info = num_to_drv.get(cnum_drv, {"code": "RACE_CTRL" if cnum_drv == 0 else f"#{cnum_drv}", "constructor": "unknown"})
                    drv_code = d_info["code"]

                    # Cross-check telemetry minimum speed on that lap if corner unknown
                    if corner_num is None and matcher is not None and tel_df is not None and not tel_df.empty and lap_n is not None and drv_code != "RACE_CTRL":
                        sub_t = tel_df[(tel_df["driver_code"] == drv_code) & (tel_df["lap_number"] == lap_n)]
                        if not sub_t.empty:
                            min_row = sub_t.loc[sub_t["speed_kmh"].idxmin()]
                            if float(min_row["speed_kmh"]) < 45.0:
                                m = matcher.match_point(
                                    x=float(min_row["x"]) if pd.notna(min_row["x"]) else None,
                                    y=float(min_row["y"]) if pd.notna(min_row["y"]) else None,
                                )
                                corner_num = m.get("corner_number")

                    dedup_key = (season, round_number, lap_n, inc_type, drv_code)
                    if dedup_key in seen_keys:
                        continue
                    if lap_n is None and ts is not None:
                        prev_ts = seen_no_lap_ts.get((inc_type, drv_code), [])
                        if any(abs(ts - p) <= 30.0 for p in prev_ts):
                            continue
                        seen_no_lap_ts.setdefault((inc_type, drv_code), []).append(ts)
                    seen_keys.add(dedup_key)

                    iid = f"INC-{season}-{round_number:02d}-L{lap_n or 0:02d}-{drv_code}-{inc_type[:6]}"
                    incidents.append(
                        {
                            "incident_id": iid,
                            "season": season,
                            "round_number": round_number,
                            "circuit_id": circuit_id,
                            "session_code": "R",
                            "lap_number": lap_n,
                            "event_time_s": ts,
                            "driver_code": drv_code,
                            "constructor_id": d_info["constructor"],
                            "incident_type": inc_type,
                            "severity": severity,
                            "corner_number": corner_num,
                            "weather_condition": _weather_at(ts),
                            "race_phase": _race_phase(lap_n),
                            "triggered_sc": trig_sc,
                            "triggered_vsc": trig_vsc,
                            "triggered_red_flag": trig_red,
                            "confidence": 0.9 if corner_num is not None else 0.82,
                            "evidence_text": msg[:400],
                            "source": "fia_race_control",
                        }
                    )

        # 2. Supplement from DNF / DSQ / DNS statuses in session_results
        for _, r in results.iterrows():
            st = str(r.get("status") or "").strip()
            up = st.upper()
            if not st or st == "Unknown" or "FINISHED" in up:
                continue
            if re.search(r"\bLAPS?\b", up) and "FORMATION" not in up:
                continue
            drv_code = str(r["driver_code"])
            lap_n = int(r["laps_completed"]) + 1 if pd.notna(r.get("laps_completed")) else None
            if any(k in up for k in ("DISQUALIFIED", "ILLEGAL", "SKID BLOCK", "EXCLUDED", "DSQ", "UNDERWEIGHT")):
                itype = "DISQUALIFICATION"
                sev = "HIGH"
            elif any(k in up for k in ("WITHDREW", "WITHDRAWN", "DID NOT START", "DNS", "NOT STARTED")):
                itype = "WITHDRAWAL"
                sev = "LOW"
            elif "ACCIDENT" in up or "COLLISION" in up or "SPUN" in up or "DAMAGE" in up or "CRASH" in up:
                itype = "COLLISION" if "COLLISION" in up else "CRASH_OR_BARRIER"
                sev = "HIGH"
            else:
                itype = "MECHANICAL_RETIREMENT"
                sev = "MEDIUM"
            if any(
                (season, round_number, lap_n, t, drv_code) in seen_keys
                or (season, round_number, None, t, drv_code) in seen_keys
                for t in (itype, "COLLISION", "CRASH_OR_BARRIER")
            ):
                continue
            seen_keys.add((season, round_number, lap_n, itype, drv_code))
            iid = f"INC-{season}-{round_number:02d}-L{lap_n or 0:02d}-{drv_code}-{itype[:6]}"
            incidents.append(
                {
                    "incident_id": iid,
                    "season": season,
                    "round_number": round_number,
                    "circuit_id": circuit_id,
                    "session_code": "R",
                    "lap_number": lap_n,
                    "event_time_s": None,
                    "driver_code": drv_code,
                    "constructor_id": str(r["constructor_id"]),
                    "incident_type": itype,
                    "severity": sev,
                    "corner_number": None,
                    "weather_condition": "UNKNOWN",
                    "race_phase": _race_phase(lap_n),
                    "triggered_sc": False,
                    "triggered_vsc": False,
                    "triggered_red_flag": False,
                    "confidence": 0.85,
                    "evidence_text": f"Official classification status: {st}",
                    "source": "session_results",
                }
            )

        if not incidents:
            self.duck.delete_rows("incidents", "season=? AND round_number=?", [season, round_number])
            return 0
        df = pd.DataFrame(incidents)
        return self.duck.upsert_df(
            "incidents",
            df,
            delete_where="season=? AND round_number=?",
            params=[season, round_number],
        )

    def get_exposure_summary(self, circuit_id: Optional[str] = None) -> Dict[str, Any]:
        where = "WHERE i.circuit_id = ?" if circuit_id else ""
        params = [circuit_id] if circuit_id else []
        by_type = self.duck.query(
            f"""
            SELECT i.incident_type, COUNT(*) AS count,
                   SUM(CASE WHEN i.triggered_sc THEN 1 ELSE 0 END) AS sc_count,
                   SUM(CASE WHEN i.triggered_red_flag THEN 1 ELSE 0 END) AS red_count
            FROM incidents i
            {where}
            GROUP BY i.incident_type
            ORDER BY count DESC
            """,
            params,
        )
        # Exposure denominator: total car-laps / corner passages
        exp = self.duck.query(
            f"""
            SELECT COALESCE(SUM(passages_count), 0) AS total_corner_passages,
                   COALESCE(SUM(encounters_count), 0) AS total_encounters,
                   COALESCE(SUM(incidents_count), 0) AS corner_attributed_incidents
            FROM corner_metrics
            {"WHERE circuit_id = ?" if circuit_id else ""}
            """,
            params,
        )
        e = exp[0] if exp else {"total_corner_passages": 0, "total_encounters": 0, "corner_attributed_incidents": 0}
        passages = max(1, int(e["total_corner_passages"]))
        enc = max(1, int(e["total_encounters"]))
        total_inc = sum(r["count"] for r in by_type)
        return {
            "total_incidents": total_inc,
            "by_type": by_type,
            "exposure": {
                "total_corner_passages": int(e["total_corner_passages"]),
                "total_encounters": int(e["total_encounters"]),
                "incidents_per_1000_passages": round(
                    (int(e["corner_attributed_incidents"]) / passages) * 1000.0, 3
                )
                if e["total_corner_passages"] > 0
                else None,
                "incidents_per_100_encounters": round((total_inc / enc) * 100.0, 2)
                if e["total_encounters"] > 0
                else None,
            },
        }
