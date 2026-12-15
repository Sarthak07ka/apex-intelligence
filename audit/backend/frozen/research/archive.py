"""Resumable OpenF1 Grand Prix acquisition. Large streams are cached per driver."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
import sqlite3
from threading import Event, Thread
from pathlib import Path
from urllib.parse import urlencode

from ingest_openf1 import BASE, PROVENANCE, fetch
from archive_quality import cache_path, failure_kind, partition_query, timestamp

SESSION_DATA = ("drivers", "laps", "stints", "pit", "weather", "race_control",
                "session_result", "starting_grid", "overtakes")
DRIVER_DATA = ("position", "intervals", "location", "car_data")


VENUE_KEYS = {"monaco": 22, "bahrain": 63}
COUNTRY_ALIASES = {"uk": "united kingdom", "usa": "united states", "uae": "united arab emirates"}
# FIA event report identifies this as Sepang, despite the OpenF1 country label.
# https://www.fia.com/news/f1-2026-bahrain-grand-prix-malaysia-preview
COUNTRY_CORRECTIONS = {(11731, 12, "2026-10-04"): "Malaysia"}


def local_date(session, start):
    raw_offset = session.get("gmt_offset")
    if not isinstance(raw_offset, str):
        return start.date().isoformat()
    try:
        hh, mm, ss = map(int, raw_offset.lstrip("+-").split(":"))
        if hh > 14 or mm >= 60 or ss >= 60:
            raise ValueError("invalid offset")
        offset = timedelta(hours=hh, minutes=mm, seconds=ss)
        if raw_offset.startswith("-"):
            offset = -offset
        return (start + offset).date().isoformat()
    except ValueError:
        return start.date().isoformat()


def country_key(country):
    if not isinstance(country, str):
        return None
    normalized = country.casefold().strip()
    return COUNTRY_ALIASES.get(normalized, normalized)


def match_session(race, sessions):
    """Reject ambiguous races, cancellation, and conflicting source identities."""
    circuit = race.get("Circuit", {})
    expected_country = country_key(circuit.get("Location", {}).get("country"))
    expected_venue = VENUE_KEYS.get(circuit.get("circuitId"))
    matches = []
    for session in sessions:
        start, end = timestamp(session.get("date_start")), timestamp(session.get("date_end"))
        if (session.get("session_name") != "Race" or session.get("is_cancelled")
                or not start or not end or not start < end < datetime.now(timezone.utc)
                or race["date"] not in (start.date().isoformat(), local_date(session, start))):
            continue
        correction = COUNTRY_CORRECTIONS.get(
            (session.get("session_key"), session.get("circuit_key"), start.date().isoformat())
        )
        actual_country = country_key(correction or session.get("country_name"))
        if expected_country and actual_country and expected_country != actual_country:
            continue
        if expected_venue and session.get("circuit_key") != expected_venue:
            continue
        matches.append(session)
    return matches[0] if len(matches) == 1 else None


def acquire(db, season, round_number, session_key, endpoint, driver=0, *, retry_unavailable=False):
    key = (season, round_number, session_key, endpoint, driver)
    previous = db.execute(
        "SELECT status, rows, error FROM partitions WHERE (season, round, session, endpoint, driver) = (?,?,?,?,?)",
        key,
    ).fetchone()
    if (previous and previous[0] == "failed" and not retry_unavailable
            and ((previous[2] or "").startswith("endpoint_or_data_unavailable:")
                 or failure_kind(previous[2]) == "endpoint_or_data_unavailable")):
        return None
    query = partition_query(session_key, driver)
    cached = cache_path(endpoint, query)
    if previous and previous[0] == "ready" and cached.is_file():
        return previous[1]
    if previous and previous[0] == "ready":
        db.execute(
            "UPDATE partitions SET status='failed',rows=NULL,error='missing_cache' "
            "WHERE (season, round, session, endpoint, driver) = (?,?,?,?,?)",
            key,
        )
        db.commit()
    PROVENANCE.clear()
    try:
        rows = fetch(endpoint, query)
        if any(row.get("session_key") != session_key or
               (driver and row.get("driver_number") != driver) for row in rows):
            raise ValueError("Unexpected session or driver in source response")
        status, count, error = ("ready" if rows else "empty"), len(rows), None
    except Exception as exc:
        status, count, error = "failed", None, f"{failure_kind(exc)}: {exc}"
    proof = json.dumps(PROVENANCE)
    db.execute("INSERT OR REPLACE INTO partitions VALUES (?,?,?,?,?,?,?,?,?,?)",
               (*key, status, count, error, proof, datetime.now(timezone.utc).isoformat()))
    db.commit()
    print(season, round_number, endpoint, driver, status, count, error or "", flush=True)
    return count


@contextmanager
def report_worker(store, args):
    """Persist actual liveness independently of the duration of a provider request."""
    path = store / "archive-worker.json"
    draft = path.with_suffix(f".{os.getpid()}.tmp")
    started = datetime.now(timezone.utc).isoformat()
    stopped = Event()

    def write(status):
        data = dict(pid=os.getpid(), started_at=started, status=status,
                    heartbeat_at=datetime.now(timezone.utc).isoformat(),
                    seasons=args.season, rounds=args.round, include_streams=args.streams)
        draft.write_text(json.dumps(data) + "\n")
        draft.replace(path)

    def pulse():
        while not stopped.wait(15):
            write("running")

    write("running")
    thread = Thread(target=pulse, name="archive-heartbeat", daemon=True)
    thread.start()
    status = "completed"
    try:
        yield
    except BaseException:
        status = "interrupted"
        raise
    finally:
        stopped.set()
        thread.join()
        write(status)


def run(args):
    store = BASE / "data"
    store.mkdir(exist_ok=True)
    with (store / "archive.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if args.wait_for_lock else fcntl.LOCK_NB))
        with report_worker(store, args), closing(sqlite3.connect(store / "archive.sqlite")) as db, closing(
            sqlite3.connect(f"file:{args.catalog.resolve()}?mode=ro", uri=True)
        ) as catalog:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS partitions (
                season INTEGER, round INTEGER, session INTEGER, endpoint TEXT, driver INTEGER,
                status TEXT, rows INTEGER, error TEXT, provenance TEXT, updated_at TEXT,
                PRIMARY KEY (season, round, session, endpoint, driver)
            )""")
            db.commit()
            for season in args.season:
                races = catalog.execute(
                    "SELECT round, body FROM races WHERE season=? ORDER BY round", (season,)
                ).fetchall()
                if not races:
                    print(season, "no results catalog", flush=True)
                    continue
                sessions = fetch("sessions", urlencode({"year": season, "session_name": "Race"}))
                for round_number, body in races:
                    if args.round and round_number not in args.round:
                        continue
                    matched = match_session(json.loads(body), sessions)
                    if not matched:
                        print(season, round_number, "no unique completed session match", flush=True)
                        continue
                    key = matched["session_key"]
                    for endpoint in SESSION_DATA:
                        acquire(db, season, round_number, key, endpoint, retry_unavailable=args.retry_unavailable)
                    if args.streams:
                        PROVENANCE.clear()
                        drivers = fetch("drivers", urlencode({"session_key": key}))
                        for driver in sorted({d["driver_number"] for d in drivers}):
                            for endpoint in DRIVER_DATA:
                                acquire(db, season, round_number, key, endpoint, driver, retry_unavailable=args.retry_unavailable)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", nargs="+", type=int, choices=range(2023, 2027),
                        default=list(range(2023, 2027)))
    parser.add_argument("--round", nargs="+", type=int)
    parser.add_argument("--retry-unavailable", action="store_true", help="Recheck previously classified unavailable endpoints")
    parser.add_argument("--streams", action="store_true",
                        help="Include large per-driver time series")
    parser.add_argument("--wait-for-lock", action="store_true", help="Queue behind the active archive run")
    parser.add_argument("--catalog", type=Path, default=BASE.parent / "backend/data/apex.sqlite")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
