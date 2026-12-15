"""Discover archived race evidence without opening raw telemetry or event artifacts."""
from collections import defaultdict
from contextlib import closing
import json
import sqlite3

ARTIFACTS = ("layout", "events", "pace", "encounters", "quality", "strategy", "pairs")


def archive_counts(path):
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT season,round,status,count(*) FROM partitions GROUP BY season,round,status")
        counts = defaultdict(dict)
        for season, round_number, status, count in rows:
            counts[season,round_number][status] = count
        return counts


def race_evidence(store, season, round_number, archive):
    stem = store / f"{season}_{round_number}"
    return {
        "analytical_index": stem.with_name(stem.name + "_analysis.sqlite").is_file(),
        "archive_partitions": archive.get((season,round_number)),
        "artifacts": {kind: stem.with_name(f"{stem.name}_{kind}.json").is_file() for kind in ARTIFACTS},
    }


def catalog(connect, store, query, *, circuits=False):
    def arg(key, default=None):
        return query.get(key, [default])[0]

    season = int(arg("season")) if arg("season") is not None else None
    if season is not None and not 2022 <= season <= 2026:
        raise ValueError("season must be 2022–2026")
    limit = int(arg("limit", "50"))
    offset = int(arg("offset", "0"))
    if not 1 <= limit <= 200 or not 0 <= offset <= 20_000:
        raise ValueError("limit must be 1–200 and offset 0–20000")
    circuit = arg("circuit")
    with connect() as db:
        args = () if season is None else (season,)
        condition = "" if season is None else " WHERE season=?"
        races = [json.loads(row["body"]) for row in db.execute(
            "SELECT body FROM races"+condition+" ORDER BY season,round", args)]
    counts = archive_counts(store/"archive.sqlite")
    output = []
    for race in races:
        geo = race["Circuit"]
        if circuit and geo["circuitId"] != circuit:
            continue
        year, rnd = int(race["season"]), int(race["round"])
        output.append({
            "id": f"{year}-{rnd}", "season": year, "round": rnd,
            "name": race["raceName"], "date": race["date"], "circuit_id": geo["circuitId"],
            "circuit_name": geo["circuitName"], "country": geo["Location"].get("country"),
            "result_rows": len(race.get("Results", [])),
            **race_evidence(store, year, rnd, counts),
        })
    if circuits:
        venues = {}
        for race in output:
            venue = venues.setdefault(race["circuit_id"], {
                "id": race["circuit_id"], "name": race["circuit_name"], "country": race["country"],
                "observed_race_count": 0, "indexed_race_count": 0, "races_with_layout_artifact": [],
            })
            venue["observed_race_count"] += 1
            venue["indexed_race_count"] += int(race["analytical_index"])
            if race["artifacts"]["layout"]:
                venue["races_with_layout_artifact"].append(race["id"])
        output = sorted(venues.values(), key=lambda row: row["id"])
    return {
        "circuits" if circuits else "races": output[offset:offset+limit],
        "total": len(output), "next_offset": offset+limit if offset+limit < len(output) else None,
        "scope": "Local catalog. Artifact presence does not establish completeness or validation.",
    }
