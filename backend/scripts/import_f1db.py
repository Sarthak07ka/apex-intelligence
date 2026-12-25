"""Offline APEX import of F1DB v2026.23.0 (F1DB contributors, CC BY 4.0).

https://github.com/f1db/f1db/releases/download/v2026.23.0/f1db-csv.zip
https://creativecommons.org/licenses/by/4.0/
Adaptations: select seasons, normalize IDs, session times and classifications.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from collections import Counter
from datetime import date
import logging
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.processing.canonical import (
    format_session_datetime_utc,
    normalize_circuit_id,
    normalize_constructor_id,
    normalize_grid_position,
    normalize_result_position,
)

logger = logging.getLogger("import_f1db")

SHA256 = "4507ecb6ccdaba59a65432bcf2645bee9473a5d7ee04e70295c420a57a353780"
CIRCUITS = {
    "melbourne": "albert_park", "montreal": "villeneuve", "austin": "americas",
    "spa-francorchamps": "spa", "spielberg": "red_bull_ring", "paul-ricard": "ricard",
    "mexico-city": "rodriguez", "las-vegas": "vegas", "lusail": "losail",
}
TEAMS = {"kick-sauber": "sauber", "racing-bulls": "rb", "alfa-romeo": "alfa"}


def parse_season(value: str) -> int:
    try:
        year = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Season must be an integer year >= 1950.") from exc
    if year < 1950:
        raise argparse.ArgumentTypeError("Season must be >= 1950.")
    return year


def read_snapshot(archive, seasons, include_future: bool = False):
    today_str = date.today().isoformat()

    def rows(name):
        with archive.open(f"f1db-{name}.csv") as stream:
            yield from csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))

    def index(name):
        return {r["id"]: r for r in rows(name)}

    circuits, countries = index("circuits"), index("countries")
    drivers, teams, gps = index("drivers"), index("constructors"), index("grands-prix")
    races, sessions, results = {}, [], []
    skipped_rounds = []
    for r in rows("races"):
        year = int(r["year"])
        if year not in seasons:
            continue
        rnd = int(r["round"])
        race_date = str(r.get("date") or "")
        if not include_future and race_date and race_date > today_str:
            skipped_rounds.append({"season": year, "round": rnd, "reason": "future_round", "race_date": race_date})
            continue
        key = dict(season=year, round_number=rnd)
        cid = r["circuitId"]
        circuit = circuits[cid]
        norm_cid = CIRCUITS.get(cid, normalize_circuit_id(cid))
        total_laps_raw = r.get("scheduledLaps") or r.get("laps")
        races[r["id"]] = dict(
            **key, race_name=gps[r["grandPrixId"]]["fullName"], official_name=r["officialName"],
            circuit_id=norm_cid, circuit_name=circuit["fullName"],
            country=countries[circuit["countryId"]]["name"], locality=circuit["placeName"],
            race_date=race_date, status="COMPLETED", source="f1db",
            # F1DB provides scheduledLaps when the event distance changed.
            total_laps=int(total_laps_raw) if total_laps_raw else None,
            format="sprint" if r["sprintRaceLaps"] else "conventional",
        )
        for code, name, day, time in (
            ("R", "Race", r["date"], r["time"]),
            ("Q", "Qualifying", r["qualifyingDate"], r["qualifyingTime"]),
        ):
            sessions.append(dict(
                **key, session_code=code, session_name=name, status="COMPLETED", source="f1db",
                session_date_utc=format_session_datetime_utc(day, time),
            ))

    ranks = {(r["raceId"], r["driverId"]): int(r["positionNumber"])
             for r in rows("races-fastest-laps") if r["raceId"] in races and r["positionNumber"]}
    for code, name in (("R", "race"), ("Q", "qualifying")):
        for r in rows(f"races-{name}-results"):
            if r["raceId"] not in races:
                continue
            driver, team = drivers[r["driverId"]], r["constructorId"]
            norm_team = TEAMS.get(team, normalize_constructor_id(team, season=int(r["year"])))
            if code == "R":
                status = r["reasonRetired"] or (r["gap"] if r["gapLaps"] else None)
                status = status or ("Finished" if r["positionNumber"] else r["positionText"])
                raw_pos = r.get("positionDisplayOrder") or r.get("positionNumber")
                details = dict(
                    grid_position=normalize_grid_position(r.get("gridPositionNumber")),
                    position=normalize_result_position(raw_pos, status=status, position_text=r.get("positionText")),
                    status=status,
                    points=float(r["points"] or 0), laps_completed=int(r["laps"] or 0),
                    time_text=(r["gap"] or r["time"] or None) if not r["gapLaps"] else None,
                    fastest_lap_rank=ranks.get((r["raceId"], r["driverId"])),
                )
            else:
                details = dict(
                    position=int(r["positionDisplayOrder"]) if r.get("positionDisplayOrder") else None,
                    status="Qualified" if r["positionNumber"] else r["positionText"], points=0,
                    time_text=r["q3"] or r["q2"] or r["q1"] or None,
                    **{f"q{i}_ms": int(v) if (v := r[f"q{i}Millis"]) else None for i in (1, 2, 3)},
                )
            results.append(dict(
                season=int(r["year"]), round_number=int(r["round"]), session_code=code,
                driver_code=driver["abbreviation"], driver_number=int(r["driverNumber"]),
                driver_name=driver["name"], constructor_id=norm_team,
                constructor_name=teams[team]["name"],
                source="f1db", **details,
            ))
    counts = Counter((r["season"], r["round_number"], r["session_code"]) for r in results)
    # Quarantine/skip incomplete rounds without aborting the entire multi-season import.
    incomplete_keys = {
        (s["season"], s["round_number"])
        for s in sessions
        if not counts[s["season"], s["round_number"], s["session_code"]]
    }
    if incomplete_keys:
        for yr, rnd in sorted(incomplete_keys):
            skipped_rounds.append({"season": yr, "round": rnd, "reason": "incomplete_classification"})
        races = {k: v for k, v in races.items() if (v["season"], v["round_number"]) not in incomplete_keys}
        sessions = [s for s in sessions if (s["season"], s["round_number"]) not in incomplete_keys]
        results = [r for r in results if (r["season"], r["round_number"]) not in incomplete_keys]
        counts = Counter((r["season"], r["round_number"], r["session_code"]) for r in results)
    return list(races.values()), sessions, results, counts, skipped_rounds


def save(races, sessions, results, counts):
    from apex.db.duck_store import DuckStore
    from apex.db.sqlite_store import SQLiteStore

    store = DuckStore()
    inserted = {}
    with duckdb.connect(str(store.db_path)) as db:
        db.execute("BEGIN")
        for table, records in (("races", races), ("sessions", sessions), ("session_results", results)):
            db.register("incoming", pd.DataFrame(records))
            if table == "races":
                for race in races:
                    existing = db.execute(
                        "SELECT circuit_id, race_date FROM races WHERE season=? AND round_number=?",
                        [race["season"], race["round_number"]],
                    ).fetchone()
                    if existing and existing[0] and existing[0] != race["circuit_id"]:
                        if existing[1] != race["race_date"]:
                            raise ValueError(f"Conflicting round: {race['season']} R{race['round_number']}")
                        race["circuit_id"] = existing[0]
                db.execute("""UPDATE races SET total_laps=i.total_laps FROM incoming i
                              WHERE races.season=i.season AND races.round_number=i.round_number
                              AND races.total_laps IS NULL""")
            if table != "session_results":
                db.execute(f"""UPDATE {table} AS t SET status='COMPLETED' FROM incoming i
                               WHERE t.season=i.season AND t.round_number=i.round_number
                               AND t.status='SCHEDULED'
                               {'AND t.session_code=i.session_code' if table == 'sessions' else ''}""")
            inserted[table] = db.execute(
                f"INSERT OR IGNORE INTO {table} BY NAME SELECT * FROM incoming"
            ).fetchone()[0]
            db.unregister("incoming")
        db.execute("COMMIT")

    ops = SQLiteStore()
    with ops.connection() as conn:
        covered = {row[0] for row in conn.execute(
            "SELECT coverage_key FROM data_coverage WHERE status='AVAILABLE' AND provenance!='f1db'"
        )}
    for race in races:
        year, rnd, cid = race["season"], race["round_number"], race["circuit_id"]
        if not ops.get_circuit(cid):
            ops.upsert_circuit(dict(
                **race, layout_version=f"{year}.meta", season_from=year, season_to=year,
                overtaking_assistance_type="ACTIVE_AERO_MOM" if year >= 2026 else "DRS",
            ))
        for code in ("R", "Q"):
            if f"{year}:{rnd:02d}:{code}:results" in covered:
                continue
            n = counts[year, rnd, code]
            ops.upsert_coverage(
                year, rnd, race["race_name"], cid, code, "results", "AVAILABLE", n, n, n,
                None, "PARTIALLY_SUPPORTED", "f1db",
                "Normalized classifications from https://github.com/f1db/f1db/releases/tag/v2026.23.0 "
                "(F1DB contributors, https://creativecommons.org/licenses/by/4.0/)",
            )
    return inserted


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--seasons", type=parse_season, nargs="+", default=list(range(2022, 2027)))
    parser.add_argument("--data-dir", type=Path, help="Override APEX_DATA_DIR")
    parser.add_argument("--expected-sha256", default=SHA256, help="Expected SHA-256 digest of the F1DB CSV ZIP")
    parser.add_argument("--strict-sha256", action="store_true", help="Abort on SHA-256 mismatch instead of warning")
    parser.add_argument("--include-future", action="store_true", help="Do not skip rounds dated in the future")
    args = parser.parse_args()
    if args.data_dir:
        os.environ["APEX_DATA_DIR"] = str(args.data_dir.resolve())
    with args.zip.open("rb") as stream:
        actual_sha = hashlib.sha256(stream.read()).hexdigest()
        if args.expected_sha256 and actual_sha != args.expected_sha256:
            msg = f"F1DB ZIP SHA-256 mismatch: expected {args.expected_sha256}, got {actual_sha}"
            if args.strict_sha256:
                parser.error(msg)
            logger.warning("%s (continuing because --strict-sha256 was not set)", msg)
        stream.seek(0)
        with ZipFile(stream) as archive:
            races, sessions, results, counts, skipped_rounds = read_snapshot(
                archive, args.seasons, include_future=args.include_future
            )
    inserted = save(races, sessions, results, counts) if races else {"races": 0, "sessions": 0, "session_results": 0}
    print(json.dumps(dict(
        sha256=actual_sha,
        inserted=inserted,
        races=len(races),
        skipped_rounds=skipped_rounds,
        classifications=Counter(r["session_code"] for r in results),
    ), indent=2))


if __name__ == "__main__":
    main()
