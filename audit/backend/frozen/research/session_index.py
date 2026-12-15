"""Build an independently replaceable, race-scoped index from existing OpenF1 cache."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
TIMED = {"car_data", "location", "position", "intervals", "laps", "pit", "weather",
         "race_control", "overtakes"}


DENSE_FIELDS = {
    "car_data": ("date", "session_key", "throttle", "speed", "rpm", "brake", "n_gear",
                 "driver_number", "meeting_key", "drs"),
    "location": ("date", "session_key", "y", "x", "z", "meeting_key", "driver_number"),
}
DENSE_KEYS = {endpoint: frozenset(fields) for endpoint, fields in DENSE_FIELDS.items()}


def encode_observation(endpoint, row, compact):
    # Versioned prefix distinguishes the packed array from legacy JSON objects.
    if compact and endpoint in DENSE_KEYS and row.keys() == DENSE_KEYS[endpoint]:
        return "@1" + json.dumps([row[field] for field in DENSE_FIELDS[endpoint]], separators=(",", ":"))
    return json.dumps(row, separators=(",", ":"))


def decode_observation(endpoint, payload):
    if payload.startswith("@1"):
        return dict(zip(DENSE_FIELDS[endpoint], json.loads(payload[2:]), strict=True))
    return json.loads(payload)


def utc_us(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone")
    return (dt - EPOCH) // timedelta(microseconds=1)


def iso_utc(value):
    return (EPOCH + timedelta(microseconds=value)).isoformat() if value is not None else None


def open_read(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def index_path(season, round_number):
    return ROOT / "data" / f"{season}_{round_number}_analysis.sqlite"


def load_partition(root, checkpoint):
    proof = json.loads(checkpoint["provenance"])
    if len(proof) != 1:
        raise ValueError("Partition provenance is ambiguous")
    url = proof[0]["url"]
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc != "api.openf1.org":
        raise ValueError("Unexpected source host")
    digest = hashlib.sha256(url.encode()).hexdigest()
    raw = (root / "cache" / "openf1" / f"{digest}.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != proof[0].get("sha256"):
        raise ValueError("Stored content hash differs from checkpoint")
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) != checkpoint["rows"]:
        raise ValueError("Content count differs from checkpoint")
    return rows, proof


def materialize_partition(db, root, checkpoint, session, compact=True):
    endpoint, driver = checkpoint["endpoint"], checkpoint["driver"]
    status = checkpoint["status"]
    source_count = checkpoint["rows"]
    rows, proof = [], []
    if status == "ready":
        try:
            rows, proof = load_partition(root, checkpoint)
            if any(row.get("session_key") != session or
                   (driver and row.get("driver_number") != driver) for row in rows):
                raise ValueError("Source rows do not match partition identity")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            rows, proof, status = [], [{"error": str(exc)}], "invalid_cache"
    times = []
    timed_count = 0

    def records():
        nonlocal timed_count
        for row in rows:
            date = row.get("date_start") if endpoint == "laps" else row.get("date")
            try:
                ts = utc_us(date) if date else None
            except (ValueError, TypeError):
                ts = None
            if ts is not None:
                timed_count += 1
                times.append(ts)
            yield endpoint, row.get("driver_number") or driver, ts, encode_observation(endpoint, row, compact)

    db.executemany("INSERT INTO samples VALUES (?,?,?,?)", records())
    times.sort()
    max_gap = max((b-a for a,b in zip(times, times[1:])), default=None) if driver else None
    if status == "ready" and endpoint in TIMED and timed_count < len(rows):
        status = "partial_timestamps"
    db.execute("INSERT INTO partitions VALUES (?,?,?,?,?,?,?,?,?)", (
        endpoint, driver, status, source_count, len(rows), times[0] if times else None,
        times[-1] if times else None, max_gap, json.dumps(proof)))


def build(season, round_number, root=ROOT, *, compact=True, target=None):
    store = root / "data"
    with closing(open_read(store / "archive.sqlite")) as manifest:
        checkpoints = manifest.execute(
            "SELECT * FROM partitions WHERE season=? AND round=? ORDER BY endpoint,driver",
            (season, round_number)).fetchall()
    sessions = {row["session"] for row in checkpoints}
    if len(sessions) != 1:
        raise ValueError("Expected exactly one archived session for this race")
    session = sessions.pop()
    if target is None:
        target = store / f"{season}_{round_number}_analysis.sqlite"
    fd, tmp = tempfile.mkstemp(prefix=".index-", dir=store)
    os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as db:
            db.executescript((ROOT / "session_index.sql").read_text())
            db.execute("INSERT INTO identity VALUES (?,?,?,?)",
                       (season, round_number, session, datetime.now(timezone.utc).isoformat()))
            for checkpoint in checkpoints:
                materialize_partition(db, root, checkpoint, session, compact=compact)
            db.execute("CREATE INDEX sample_lookup ON samples(endpoint,driver,time_us)")
            db.execute("CREATE INDEX timeline_lookup ON samples(endpoint,time_us)")
            db.commit()
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season", type=int)
    parser.add_argument("round", type=int)
    parser.add_argument("--legacy-json", action="store_true", help="Write only legacy object payloads")
    args = parser.parse_args()
    print(build(args.season, args.round, compact=not args.legacy_json))


if __name__ == "__main__":
    main()
