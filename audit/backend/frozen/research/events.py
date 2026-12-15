"""Offline reconstruction of race-order candidates from cached OpenF1 evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import events_bahrain, events_baku, events_jeddah, events_melbourne
else:
    import events_bahrain
    import events_baku
    import events_jeddah
    import events_melbourne

BASE = Path(__file__).resolve().parent
OPENF1 = "https://api.openf1.org/v1"
FIA_MONACO = "https://www.fia.com/news/f1-leclerc-takes-emotional-home-win-monaco-ahead-piastri-and-sainz"
FIA_OCON = ("https://www.fia.com/sites/default/files/decision-document/2024%20Monaco%20Grand%20Prix"
            "%20-%20Infringement%20-%20Car%2031%20-%20Causing%20a%20collision.pdf")
F1_MONACO = ("https://www.formula1.com/en/latest/article/leclerc-clinches-long-awaited-home-win"
             "-in-monaco-ahead-of-piastri-and-sainz.4EmeQeb2P27aS8yGIVMOEO")


def seconds(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.timestamp() if parsed.tzinfo else None
    except (TypeError, ValueError):
        return None


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def event_id(kind, session, *parts):
    digest = hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:20]
    return f"{kind}-{session}-{digest}"


def cache_source(endpoint, session, driver=None, directory=BASE / "cache" / "openf1"):
    url = f"{OPENF1}/{endpoint}?session_key={session}"
    if driver is not None:
        url += f"&driver_number={driver}"
    path = directory / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    if not path.is_file():
        return [], {"url": url, "status": "missing"}
    try:
        payload = path.read_bytes()
        rows = json.loads(payload)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or row.get("session_key") != session or
            (driver is not None and row.get("driver_number") != driver) for row in rows
        ):
            raise ValueError("source identity mismatch")
    except (OSError, ValueError):
        return [], {"url": url, "status": "invalid"}
    return rows, {"url": url, "status": "observed", "sha256": hashlib.sha256(payload).hexdigest()}


class Series:
    def __init__(self, rows, timestamp="date"):
        pairs = [(seconds(row.get(timestamp)), row) for row in rows]
        pairs = sorted((pair for pair in pairs if pair[0] is not None), key=lambda pair: pair[0])
        self.times = [pair[0] for pair in pairs]
        self.rows = [pair[1] for pair in pairs]

    def at(self, when, *, strict=False):
        boundary = bisect_left if strict else bisect_right
        index = boundary(self.times, when) - 1
        return self.rows[index] if index >= 0 else None

    def near(self, when, limit):
        index = bisect_left(self.times, when)
        indices = [i for i in (index - 1, index) if 0 <= i < len(self.times)]
        if not indices:
            return None
        i = min(indices, key=lambda n: abs(self.times[n] - when))
        return self.rows[i] if abs(self.times[i] - when) <= limit else None


def lap_context(laps, when):
    row = laps.at(when)
    if not row or not row.get("lap_duration"):
        return None
    if when - seconds(row["date_start"]) > row["lap_duration"] + 2:
        return None
    return row["lap_number"]


def tyre_context(stints, driver, lap):
    if lap is None:
        return None
    matches = [row for row in stints if row.get("driver_number") == driver
               and (row.get("lap_start") or 0) > 0
               and row["lap_start"] <= lap <= (row.get("lap_end") or 0)]
    if len(matches) != 1:
        return None
    row = matches[0]
    age = row.get("tyre_age_at_start")
    return {"compound": row.get("compound"), "age_laps_estimated":
            age + lap - row["lap_start"] if isinstance(age, int) else None,
            "stint_number": row.get("stint_number")}


def classify(candidate, context, session):
    stamp = seconds(candidate["date"])
    attacker = candidate["overtaking_driver_number"]
    defender = candidate["overtaken_driver_number"]
    corroboration = None
    reviewer = {7953: events_bahrain, 7779: events_jeddah, 7787: events_melbourne, 9070: events_baku}.get(session)
    if reviewer is not None and (reviewed := reviewer.reference(candidate)) is not None:
        return reviewed
    if session == 9523:
        # Distinguish the subsequent, press-identified pass for P13 from an
        # earlier restart-era candidate involving the same pair for P14.
        if (attacker, defender, candidate.get("position")) == (77, 2, 13) and (
            candidate["date"].startswith("2024-05-26T14:52:")
        ):
            corroboration = {"url": F1_MONACO, "reported_location": "Mirabeau",
                             "detail": "Race report identifies Bottas passing Sargeant for P13."}
        if attacker == 18 and defender in (24, 2) and (
            candidate["date"].startswith(("2024-05-26T14:58:", "2024-05-26T14:59:"))
        ):
            corroboration = {"url": F1_MONACO, "reported_location": None,
                             "detail": "Race report describes Stroll passing both cars after switching to soft tyres."}
    if corroboration:
        return "corroborated_on_track_pass", "corroborated", corroboration
    if (session == 9523 and context["phase"] == "opening_lap"
            and attacker == 31 and defender == 10
            and candidate["date"].startswith("2024-05-26T13:04:00.")):
        return "collision_related_exchange", "corroborated", {
            "url": FIA_OCON, "reported_location": "Turn 8",
            "detail": "Stewards documented an overtaking attempt that ended in contact.",
        }
    if context["phase"] in ("red_flag", "restart_procedure", "virtual_safety_car", "safety_car"):
        return "neutralized_position_change", "contextual", None
    if context["phase"] == "opening_lap":
        return "opening_lap_position_change", "contextual", None
    if any(pit["possible_window_start"] <= stamp <= pit["possible_window_end"]
           for pit in context["pit_candidates"]):
        return "pit_cycle_candidate", "contextual", None
    return "unresolved", "provider_only", None


def flags_at(messages, when):
    phase = "unknown"
    aligned = []
    for stamp, row in zip(messages.times, messages.rows):
        if stamp > when:
            break
        message = row.get("message") or ""
        if message == "SESSION STARTED":
            phase = "opening_lap" if phase == "unknown" else "restart_procedure"
        elif message == "RED FLAG":
            phase = "red_flag"
        elif message == "VIRTUAL SAFETY CAR DEPLOYED":
            phase = "virtual_safety_car"
        elif message == "SAFETY CAR DEPLOYED":
            phase = "safety_car"
        elif message == "TRACK CLEAR" and phase in ("virtual_safety_car", "safety_car"):
            phase = "race_running"
        elif message == "STANDING START":
            phase = "race_running"
        elif message == "DRS ENABLED" and phase in ("opening_lap", "restart_procedure"):
            # Session-wide DRS enablement is evidence of resumed racing.
            # Zone notices and preparation messages do not clear neutralisation.
            phase = "race_running"
        elif message == "CHEQUERED FLAG":
            phase = "finished"
        else:
            continue
        aligned.append(row)
    return phase, aligned[-1:]  # the message defining the latest known state


def position(row):
    return ({"position": row.get("position"), "last_reported_at": row["date"]}
            if row else None)


def pit_context(pits, drivers, when):
    result = []
    for row in pits:
        stamp = seconds(row.get("date"))
        if stamp is None or row.get("driver_number") not in drivers:
            continue
        if abs(stamp - when) <= 90:
            duration = row.get("lane_duration")
            pad = min(60, duration) if isinstance(duration, (int, float)) and duration > 0 else 30
            # OpenF1 documents a report timestamp without a start/end assignment.
            result.append({"driver": row["driver_number"], "timestamp": row["date"],
                           "lane_duration_s": duration, "possible_window_start": stamp - pad,
                           "possible_window_end": stamp + pad})
    return result


def incident_reports(session, control):
    if session == 9070:
        a = events_baku
        return [{"id": event_id("incident", session, "de-vries-wall"),
                 "session_key": session, "lap": None, "timestamp": None, "drivers": [21],
                 "classification": "single_car_crash", "confidence": "corroborated",
                 "location": {"number": 5, "name": "Turn 5 wall",
                              "coordinate": None, "confidence": "reported"},
                 "consequences": ["De Vries retired; a safety car followed."],
                 "race_control_messages": [row for row in control
                     if row.get("lap_number") in (10, 11) and row.get("message") == "SAFETY CAR DEPLOYED"],
                 "supporting_sources": [a.REPORT, a.SC_DEBRIEF, a.CLASSIFICATION]}]
    if session == 7787:
        a = events_melbourne
        records = [
            ("leclerc-stroll", [16,18], 1, 3, "collision", ["Leclerc retired."],
             ("CARS 16 (LEC) AND 18 (STR)", "CARS 18 (STR) AND 16 (LEC)"), [a.REPORT, a.FIA]),
            ("albon-turn-seven", [23], 7, 7, "single_car_crash", ["Albon retired; a red flag followed."],
             (), [a.REPORT, a.FIA]),
            ("magnussen-wall", [20], 54, 2, "single_car_crash", ["Magnussen retired; a safety car and red flag followed."],
             (), [a.REPORT, a.FIA]),
            ("sainz-alonso-restart", [55,14], 57, 1, "collision", ["Sainz received a five-second penalty."],
             ("CARS 14 (ALO) AND 55 (SAI)", "5 SECOND TIME PENALTY FOR CAR 55"), [a.DECISION, a.CLASSIFICATION]),
            ("gasly-ocon-restart", [10,31], 57, 2, "collision", ["Both Alpines retired."],
             ("CARS 10 (GAS) AND 31 (OCO)",), [a.REPORT, a.FIA]),
        ]
        return [
            {"id": event_id("incident", session, key), "session_key": session, "lap": lap,
             "timestamp": None, "drivers": drivers, "classification": kind,
             "confidence": "corroborated", "location": {"number": turn, "name": f"Turn {turn}",
                "coordinate": None, "confidence": "reported"},
             "consequences": consequences,
             "race_control_messages": [row for row in control if any(
                 fragment in (row.get("message") or "") for fragment in fragments)],
             "supporting_sources": sources}
            for key, drivers, lap, turn, kind, consequences, fragments, sources in records
        ]

    if session == 7779:
        evidence = [row for row in control if row.get("lap_number") in (17,18,19)
                    and "SAFETY CAR DEPLOYED" in (row.get("message") or "")]
        return [{"id": event_id("incident", session, "stroll-retirement"),
                 "session_key": session, "lap": None, "timestamp": None, "drivers": [18],
                 "classification": "retirement", "confidence": "corroborated",
                 "location": {"number": None, "name": None, "coordinate": None, "confidence": "unknown"},
                 "consequences": ["Stroll retired; safety car deployed."],
                 "race_control_messages": evidence,
                 "supporting_sources": [events_jeddah.REPORT, events_jeddah.FIA]}]
    if session == 7953:
        definitions = [
            ("stroll-alonso-opening-contact", [18, 14], 1, "collision", 4, "Turn 4",
             ("TURN 4 INCIDENT INVOLVING CARS 18 (STR) AND 14 (ALO)",),
             ["Both drivers continued.", "Stewards reviewed and did not investigate further."]),
            ("leclerc-retirement-vsc", [16], 41, "retirement", 14, "penultimate corner",
             ("VIRTUAL SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR ENDING"),
             ["Retirement. A virtual safety car followed."]),
        ]
        return [
            {"id": event_id("incident", session, key), "session_key": session,
             "lap": lap, "timestamp": None, "drivers": drivers, "classification": kind,
             "confidence": "corroborated", "location": {"number": turn, "name": name,
                 "coordinate": None, "confidence": "reported"},
             "consequences": consequences,
             "race_control_messages": [row for row in control if any(
                 fragment in (row.get("message") or "") for fragment in fragments)],
             "supporting_sources": [events_bahrain.REPORT, events_bahrain.CLASSIFICATION]}
            for key, drivers, lap, kind, turn, name, fragments, consequences in definitions
        ]
    if session != 9523:
        return []
    definitions = [
        ("sainte-devote-contact", [55, 81], 1, "Sainte Dévote",
         ["LAP 1 TURN 1 INCIDENT", "INCIDENT INVOLVING CARS 55 (SAI) AND 81 (PIA)"],
         [FIA_MONACO], ["Sainz punctured a tyre and rejoined for the restart."]),
        ("opening-lap-uphill-crash", [11, 20, 27], None, "Uphill after Sainte Dévote",
         [], [FIA_MONACO], ["Three retirements.", "Race suspended after the opening-lap incidents."]),
        ("portier-contact", [10, 31], 8, "Portier",
         ["CARS 10 (GAS) AND 31 (OCO)", "PENALTY FOR CAR 31 (OCO)"],
         [FIA_OCON, FIA_MONACO], ["Ocon retired.", "Stewards imposed a ten-second penalty, converted to a five-place grid drop."]),
    ]
    records = []
    for key, drivers, turn, name, matches, sources, consequences in definitions:
        evidence = [row for row in control if any(fragment in row.get("message", "") for fragment in matches)]
        records.append({"id": event_id("incident", session, key), "session_key": session,
                        "lap": 1, "timestamp": None, "drivers": drivers,
                        "classification": "collision", "confidence": "corroborated",
                        "location": {"number": turn, "name": name, "coordinate": None,
                                     "confidence": "reported"},
                        "consequences": consequences, "race_control_messages": evidence,
                        "supporting_sources": sources})
    return records


def reconstruct(season, round_number, session, get=cache_source):
    def source(kind, driver=None):
        return get(kind, session, driver)

    candidates, candidate_ref = source("overtakes")
    laps, lap_ref = source("laps")
    stints, stint_ref = source("stints")
    control, control_ref = source("race_control")
    pits, pit_ref = source("pit")
    weather, weather_ref = source("weather")
    weather_series = Series(weather)
    phases = Series(control)
    events = {}
    by_driver = {}
    requested = collections_for_drivers(candidates)
    # Process one driver's streams at a time to avoid keeping a race in memory.
    for driver, requests in requested.items():
        by_driver[driver] = driver_windows(driver, requests, laps, stints, source)

    for candidate in candidates:
        stamp = seconds(candidate.get("date"))
        attacker = candidate.get("overtaking_driver_number")
        defender = candidate.get("overtaken_driver_number")
        if stamp is None or not isinstance(attacker, int) or not isinstance(defender, int) or attacker == defender:
            continue
        ident = event_id("pass", session, utc(stamp), attacker, defender, candidate.get("position"))
        if ident in events:
            continue
        phase, messages = flags_at(phases, stamp)
        # Opening-lap duration is unavailable in the Monaco lap feed because
        # race restarted from a reset order. Race control bounds that interval.
        if phase == "opening_lap" and session != 9523:
            approximate_lap = by_driver[attacker][stamp]["lap"]
            phase = "opening_lap" if approximate_lap == 1 else "unknown"
        pit_candidates = pit_context(pits, (attacker, defender), stamp)
        classification, confidence, citation = classify(
            candidate, {"phase": phase, "pit_candidates": pit_candidates}, session
        )
        a = by_driver[attacker][stamp]
        d = by_driver[defender][stamp]
        aligned = pair_comparison(a["samples"], d["samples"])
        weather_sample = weather_at(weather_series, stamp)
        reasons = {
            "collision_related_exchange": ["Stewards describe a collision during the attempt."],
            "opening_lap_position_change": ["Observed timing change within the opening lap."],
            "neutralized_position_change": ["Timing update during a neutralized or restart interval."],
            "corroborated_pit_cycle_exchange": [citation["detail"]] if citation else [],
            "corroborated_retirement_exchange": [citation["detail"]] if citation else [],
            "temporary_on_track_exchange": [citation["detail"]] if citation else [],
            "pit_cycle_candidate": ["Timing overlaps the broad screening window of a pit report."],
            "unresolved": ["No independent or conclusive contextual evidence."],
        }
        events[ident] = {
            "id": ident, "season": season, "round": round_number, "session_key": session,
            "timestamp": utc(stamp), "timing_basis": "provider_order_change",
            "lap": (citation or {}).get("reported_lap") or (1 if phase == "opening_lap" else a["lap"]),
            "lap_basis": "reported" if (citation or {}).get("reported_lap") else "approximate",
            "attacker": attacker, "defender": defender, "provider_position_after": candidate.get("position"),
            "classification": classification, "confidence": confidence,
            "exclusion_reasons": reasons.get(classification, []),
            "location": {"name": citation["reported_location"], "number": citation.get("reported_turn"),
                         "confidence": "reported"} if citation and citation["reported_location"] else None,
            "race_phase": phase, "race_control": messages, "pit_candidates": pit_candidates,
            "evidence": [candidate_ref, lap_ref, stint_ref, control_ref, pit_ref, weather_ref],
            "corroboration": citation,
            "autopsy": {"attacker": a, "defender": d, "comparison": aligned,
                        "weather": weather_sample, "contributing_factors": tyre_factors(a, d),
                        "causal_attribution": None,
                        "limitations": [
                            "Offsets are relative to a provider timing update, not the exact physical pass.",
                            "Speed difference between samples is not longitudinal closing speed.",
                            "No numbered corner inferred from coordinates.",
                            "Race order, tyre age and lap timing can disagree around pit and restart boundaries.",
                        ]},
        }
    records = sorted(events.values(), key=lambda x: (seconds(x["timestamp"]), x["id"]))
    incidents = incident_reports(session, control)
    roster, roster_ref = source("drivers")
    drivers = {row["driver_number"]: row for row in roster if "driver_number" in row}
    for incident in incidents:
        incident["driver_context"] = {
            str(n): {"driver_name": drivers.get(n, {}).get("full_name"),
                     "team_name": drivers.get(n, {}).get("team_name")}
            for n in incident["drivers"]
        }
        incident["driver_context_provenance"] = roster_ref
    return {"season": season, "round": round_number, "session_key": session,
            "overtakes": records, "incidents": incidents,
            "findings": tyre_finding(session, records),
            "summary": {"provider_rows": len(candidates), "classified_candidates": len(records),
                        "by_classification": dict(Counter(x["classification"] for x in records)),
                        "independent_validation": "Selected case corroboration only. No random validation set or precision/recall."}}


def weather_at(series, stamp):
    row = series.at(stamp)
    if not row or stamp - seconds(row["date"]) > 90:
        return None
    return {"observed_at": row["date"], "rainfall": row.get("rainfall"),
            "track_temperature_c": row.get("track_temperature"),
            "air_temperature_c": row.get("air_temperature")}


def tyre_factors(attacker, defender):
    a, d = attacker["tyre"], defender["tyre"]
    if not a or not d:
        return []
    younger = a["age_laps_estimated"]
    older = d["age_laps_estimated"]
    return [{"factor": "tyre_difference", "status": "estimated_context",
             "attacker_compound": a["compound"], "defender_compound": d["compound"],
             "attacker_age_minus_defender_laps":
                 younger - older if younger is not None and older is not None else None,
             "causality": "not_established"}]



def tyre_finding(session, records):
    cases = []
    for record in records:
        if record["classification"] != "corroborated_on_track_pass":
            continue
        a = record["autopsy"]["attacker"]["tyre"]
        d = record["autopsy"]["defender"]["tyre"]
        if a and d and a["age_laps_estimated"] is not None and d["age_laps_estimated"] is not None:
            cases.append({"event_id": record["id"], "attacker_compound": a["compound"],
                          "defender_compound": d["compound"],
                          "attacker_age_minus_defender_laps":
                              a["age_laps_estimated"] - d["age_laps_estimated"]})
    if not cases:
        return []
    return [{
        "id": event_id("finding", session, "corroborated-pass-tyre-age"),
        "question": "Did the attackers have younger tyres in the corroborated cases?",
        "dataset": "OpenF1 lap and stint records joined to selected reports of on-track passes.",
        "method": "Match event time to each driver's approximate lap, then infer tyre age from the unique covering stint.",
        "sample_size": len(cases), "cases": cases,
        "result": {"younger_tyre_cases": sum(x["attacker_age_minus_defender_laps"] < 0 for x in cases)},
        "uncertainty": "Approximate lap alignment and provider tyre-age reporting. Cases were selected by report coverage.",
        "alternatives": ["Compound", "Traffic", "Driver and constructor", "Strategy before the pass"],
        "implication": "Use these cases to design a comparison with unsuccessful encounters; no population effect can be inferred.",
        "validation": "descriptive_selected_cases",
        "references": [{7953: events_bahrain.REPORT, 7779: events_jeddah.REPORT, 7787: events_melbourne.REPORT, 9070: events_baku.REPORT}.get(session, F1_MONACO)],
    }]



def collections_for_drivers(candidates):
    requests = {}
    for row in candidates:
        stamp = seconds(row.get("date"))
        for driver in (row.get("overtaking_driver_number"), row.get("overtaken_driver_number")):
            if stamp is not None and isinstance(driver, int):
                requests.setdefault(driver, set()).add(stamp)
    return requests


def sampled(series, target, tolerance, fields):
    row = series.near(target, tolerance)
    if row is None:
        return None
    result = {key: row.get(key) for key in fields}
    if "throttle" in result and result["throttle"] not in range(101):
        result["throttle"] = None
    if "brake" in result and result["brake"] not in (0, 100):
        result["brake"] = None
    if "x" in result and (not all(isinstance(result.get(axis), (int, float)) for axis in ("x", "y", "z"))
                          or all(result[axis] == 0 for axis in ("x", "y", "z"))):
        return None
    return {**result, "observed_at": row["date"], "offset_s": round(seconds(row["date"]) - target, 3)}


def driver_windows(driver, requests, laps, stints, source):
    position_rows, position_ref = source("position", driver)
    interval_rows, interval_ref = source("intervals", driver)
    car_rows, car_ref = source("car_data", driver)
    location_rows, location_ref = source("location", driver)
    positions, intervals, car, location = map(Series, (position_rows, interval_rows, car_rows, location_rows))
    timing = Series([row for row in laps if row.get("driver_number") == driver], "date_start")
    out = {}
    for stamp in requests:
        lap = lap_context(timing, stamp)
        pace = [row for row in timing.rows if lap and lap - 3 <= row["lap_number"] < lap
                and row.get("lap_duration") and not row.get("is_pit_out_lap")]
        out[stamp] = {
            "driver": driver, "lap": lap, "tyre": tyre_context(stints, driver, lap),
            "position_before": position(positions.at(stamp, strict=True)),
            "position_after": position(positions.at(stamp + 2)),
            "offset_after_s": 2,
            "preceding_lap_times": [
                {"lap": row["lap_number"], "duration_s": row["lap_duration"]} for row in pace
            ],
            "evidence": [position_ref, interval_ref, car_ref, location_ref],
            "samples": [{"target_at": utc(stamp + offset), "relative_s": offset,
                         "car": sampled(car, stamp + offset, .5, ("speed", "throttle", "brake", "n_gear")),
                         "location": sampled(location, stamp + offset, .5, ("x", "y", "z")),
                         "interval": sampled(intervals, stamp + offset, 2, ("gap_to_leader", "interval"))}
                        for offset in (-15, -10, -5, -2, 0, 2, 5)],
        }
    return out


def pair_comparison(attacker, defender):
    points = []
    for a, d in zip(attacker, defender):
        ac, dc = a["car"], d["car"]
        speed_delta = None
        if ac and dc and all(isinstance(x.get("speed"), (float, int)) for x in (ac, dc)):
            if abs(seconds(ac["observed_at"]) - seconds(dc["observed_at"])) <= .5:
                speed_delta = ac["speed"] - dc["speed"]
        points.append({"relative_s": a["relative_s"], "speed_delta_kmh": speed_delta})
    return points


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=2024)
    parser.add_argument("--round", type=int, default=8)
    parser.add_argument("--session", type=int, default=9523)
    args = parser.parse_args()
    if (args.season, args.round, args.session) not in {(2024, 8, 9523), (2023, 1, 7953), (2023, 2, 7779), (2023, 3, 7787), (2023, 4, 9070)}:
        parser.error("Reviewed mappings are Monaco 2024 (9523) Bahrain 2023 (7953), Jeddah 2023 (7779), Melbourne 2023 (7787), and Baku 2023 (9070)")
    report = reconstruct(args.season, args.round, args.session)
    path = BASE / "data" / f"{args.season}_{args.round}_events.json"
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", mode="w", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(report, file, allow_nan=False, separators=(",", ":"))
            file.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    print(json.dumps(report["summary"], indent=2))
    print(f"{len(report['incidents'])} incident records saved to {path}")


if __name__ == "__main__":
    main()
