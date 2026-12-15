"""Read-only v1 contracts. Historical acquisition runs independently."""
from contextlib import closing
import json
import re

from backend.event_catalog import event_catalog
from research.strategy import evaluate_pit_windows
from research.session_index import ROOT, decode_observation, index_path, iso_utc, open_read, utc_us

STREAMS = {"car_data", "location", "position", "intervals", "weather", "race_control",
           "laps", "pit", "overtakes"}
STATE_WINDOWS = {"car_data": 750_000, "location": 750_000, "intervals": 5_000_000,
                 "position": 120_000_000, "weather": 120_000_000}


def timeline_query(db, endpoint, driver, start, end, limit, offset):
    driver_clause = " AND driver=?" if driver is not None else ""
    args = [endpoint, start, end]
    if driver is not None:
        args.append(driver)
    rows = db.execute(
        "SELECT time_us, driver, payload FROM samples WHERE endpoint=? AND time_us>=? "
        "AND time_us<?" + driver_clause + " ORDER BY time_us,rowid LIMIT ? OFFSET ?",
        (*args, limit + 1, offset)).fetchall()
    return {
        "channel": endpoint, "start": iso_utc(start), "end": iso_utc(end),
        "samples": [{"observed_at": iso_utc(row["time_us"]), "driver": row["driver"] or None,
                     "observation": decode_observation(endpoint, row["payload"])} for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
        "evidence": "observed_at_source_timestamp",
    }


def observed_state(db, driver, at):
    output = {}
    for endpoint, max_age in STATE_WINDOWS.items():
        source_driver = 0 if endpoint == "weather" else driver
        row = db.execute(
            "SELECT time_us,payload FROM samples WHERE endpoint=? AND driver=? "
            "AND time_us BETWEEN ? AND ? ORDER BY time_us DESC,rowid DESC LIMIT 1",
            (endpoint, source_driver, at - max_age, at)).fetchone()
        output[endpoint] = None if row is None else {
            "observed_at": iso_utc(row["time_us"]), "age_ms": (at - row["time_us"]) / 1000,
            "observation": decode_observation(endpoint, row["payload"]),
        }
    lap = db.execute(
        "SELECT time_us,payload FROM samples WHERE endpoint='laps' AND driver=? "
        "AND time_us<=? ORDER BY time_us DESC LIMIT 1", (driver, at)).fetchone()
    output["lap"] = None
    output["tyres"] = None
    if lap:
        observation = json.loads(lap["payload"])
        duration = observation.get("lap_duration")
        number = observation.get("lap_number")
        if duration and at < lap["time_us"] + duration * 1_000_000:
            output["lap"] = {"lap_number": number, "started_at": iso_utc(lap["time_us"])}
            stints = [json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM samples WHERE endpoint='stints' AND driver=?", (driver,))]
            supported = [s for s in stints if isinstance(s.get("lap_start"), int) and
                         isinstance(s.get("lap_end"), int) and s["lap_start"] <= number <= s["lap_end"]]
            if len(supported) == 1:
                stint = supported[0]
                age = stint.get("tyre_age_at_start")
                output["tyres"] = {
                    "compound": stint.get("compound"),
                    "estimated_age_laps_at_lap_start": (
                        age + number - stint["lap_start"] if isinstance(age, int) else None),
                    "stint": stint.get("stint_number"),
                }
    return {"at": iso_utc(at), "driver": driver, "state": output,
            "evidence": "bounded_prior_observations; lap and tyre context derived",
            "maximum_age_ms": {key: value / 1000 for key, value in STATE_WINDOWS.items()}}


def artifact(season, round_number, kind):
    file = ROOT / "data" / f"{season}_{round_number}_{kind}.json"
    if file.is_file():
        return json.loads(file.read_text()), 200
    return {"error": "Research artifact is unavailable", "available": False}, 404


PREDICTIVE_REPORTS = {
    "close-gap": "predictive_gap.json",
    "close-gap-replication": "predictive_gap_replication.json",
    "next-lap-pace": "predictive_pace.json",
    "pace-regime": "predictive_pace_regime.json",
    "pit-cost": "predict_strategy.json",
}


def prediction_report(path):
    if path == "/api/v1/prediction/reports":
        return {"reports": [
            {"id": key, "available": (ROOT / "data" / filename).is_file(),
             "resource": "/api/v1/prediction/reports/" + key}
            for key, filename in PREDICTIVE_REPORTS.items()
        ], "status": "research_backtests_only"}, 200
    key = path.removeprefix("/api/v1/prediction/reports/")
    filename = PREDICTIVE_REPORTS.get(key)
    if filename is not None:
        report = ROOT / "data" / filename
        if report.is_file():
            return json.loads(report.read_text()), 200
    return {"error": "Predictive research report unavailable", "available": False}, 404


def dispatch(path, query, coverage, archive_coverage, jobs):
    if path in ("/api/v1/overtakes", "/api/v1/incidents"):
        return event_catalog(ROOT / "data", path.rsplit("/",1)[1], query), 200
    if path == "/api/v1/prediction/reports" or path.startswith("/api/v1/prediction/reports/"):
        return prediction_report(path)
    if path == "/api/v1/coverage":
        return {"catalog": coverage(), "archive": archive_coverage()}, 200
    if path == "/api/v1/processing":
        return archive_coverage()["processing"], 200
    if path == "/api/v1/jobs":
        return {"jobs": jobs()}, 200

    event_route = re.fullmatch(
        r"/api/v1/races/(20\d\d)-(\d{1,2})/events/((?:pass|incident)-[0-9]+-[0-9a-f]+)(/autopsy)?", path)
    if event_route:
        season, round_number = map(int, event_route.groups()[:2])
        data, status = artifact(season, round_number, "events")
        if status != 200:
            return data, status
        record = next((row for key in ("overtakes", "incidents") for row in data.get(key, [])
                       if row.get("id") == event_route[3]), None)
        if record is None or (event_route[4] and record.get("autopsy") is None):
            return {"error": "Event or autopsy is unavailable"}, 404
        return ({"id": record["id"], "autopsy": record["autopsy"]} if event_route[4] else record), 200

    route = re.fullmatch(r"/api/v1/races/(20\d\d)-(\d{1,2})/(coverage|telemetry|timeline|state|replay|layout|events|strategy|simulate|quality|encounters|pace|pairs|stints)", path)
    if not route:
        return {"error": "Unknown v1 endpoint"}, 404
    season, round_number = map(int, route.groups()[:2])
    endpoint = route[3]
    if endpoint == "simulate":
        params = {key: query[key][0] for key in (
            "laps_remaining", "old_age", "pit_after", "old_slope", "new_slope", "new_delta", "pit_cost")}
        result = evaluate_pit_windows(
            int(params["laps_remaining"]), int(params["old_age"]),
            [int(value) for value in params["pit_after"].split(",")],
            *[float(params[key]) for key in ("old_slope", "new_slope", "new_delta", "pit_cost")])
        return result, 200
    if endpoint in {"layout", "events", "strategy", "quality", "encounters", "pace", "pairs"}:
        return artifact(season, round_number, endpoint)
    file = index_path(season, round_number)
    if not file.is_file():
        return {"error": "Race has no analytical index", "available": False}, 404
    with closing(open_read(file)) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        if endpoint == "coverage":
            partitions = []
            for row in db.execute("SELECT * FROM partitions ORDER BY endpoint,driver"):
                part = dict(row)
                part["provenance"] = json.loads(part["provenance"] or "[]")
                part["first_observation"] = iso_utc(part.pop("first_us"))
                part["last_observation"] = iso_utc(part.pop("last_us"))
                partitions.append(part)
            return {"race": identity, "partitions": partitions,
                    "completeness": "Counts and observed spans; no assumed full-session coverage"}, 200

        if endpoint == "stints":
            driver = int(query["driver"][0]) if "driver" in query else None
            if driver is not None and driver <= 0:
                raise ValueError("driver must be a positive race car number")
            state = db.execute("SELECT state,stored_count,provenance FROM partitions "
                               "WHERE endpoint='stints' AND driver=0").fetchone()
            if state is None or state["state"] not in ("ready", "empty"):
                return {"race": identity, "available": False, "stints": None}, 404
            values = db.execute("SELECT driver,payload FROM samples WHERE endpoint='stints'"
                                + (" AND driver=?" if driver is not None else "") + " ORDER BY driver,rowid",
                                (driver,) if driver is not None else ())
            stints = []
            for row in values:
                item = json.loads(row["payload"])
                start, end = item.get("lap_start"), item.get("lap_end")
                valid = isinstance(start,int) and isinstance(end,int) and 1 <= start <= end
                stints.append({"driver": row["driver"], "compound": item.get("compound"),
                               "stint_number": item.get("stint_number"),
                               "start_lap": start if valid else None, "end_lap": end if valid else None,
                               "age_at_start_laps": item.get("tyre_age_at_start"),
                               "evidence": "source_observation", "bounds_usable": valid})
            return {"race": identity, "available": True, "stints": stints,
                    "coverage": {**dict(state), "provenance": json.loads(state["provenance"])}, "scope": "Usable numeric bounds do not establish nonoverlapping stints"}, 200

        def value(key, default=None):
            return query.get(key, [default])[0]

        driver = int(value("driver")) if value("driver") is not None else None
        if driver is not None and driver <= 0:
            raise ValueError("driver must be a positive race car number")
        if endpoint in {"state", "replay"}:
            if not value("at"):
                raise ValueError("state and replay require at")
            at = utc_us(value("at"))
            if endpoint == "state":
                if driver is None:
                    raise ValueError("state requires driver")
                return {**observed_state(db, driver, at), "race": identity}, 200
            roster = [row[0] for row in db.execute(
                "SELECT DISTINCT driver FROM samples WHERE endpoint='drivers' AND driver>0 ORDER BY driver")]
            if driver is not None:
                roster = [number for number in roster if number == driver]
            return {"race": identity, "at": iso_utc(at),
                    "drivers": [observed_state(db, number, at) for number in roster]}, 200
        channel = value("channel", "car_data" if endpoint == "telemetry" else "race_control")
        if channel not in STREAMS or (endpoint == "telemetry" and channel not in {"car_data", "location"}):
            raise ValueError("Unknown channel for endpoint")
        if endpoint == "telemetry" and driver is None:
            raise ValueError("telemetry requires driver")
        if not value("start") or not value("end"):
            raise ValueError("start and end timezone-aware timestamps are required")
        start, end = utc_us(value("start")), utc_us(value("end"))
        limit, offset = int(value("limit", "500")), int(value("offset", "0"))
        if not 0 < end - start <= 300_000_000 or not 1 <= limit <= 2000 or not 0 <= offset <= 50_000:
            raise ValueError("Maximum window 300 s; limit 1–2000; offset 0–50000")
        return {**timeline_query(db, channel, driver, start, end, limit, offset), "race": identity}, 200
