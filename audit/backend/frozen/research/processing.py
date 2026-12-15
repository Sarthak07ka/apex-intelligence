"""Build local race indexes as complete dense-stream races arrive."""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time

from research.session_index import ROOT, build, open_read

REQUIRED = {"car_data", "location"}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def atomic_write(path, payload):
    # Only one worker may write these files. Heartbeat and job state use distinct paths.
    draft = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        draft.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def eligible(rows):
    """Require ready car and location partitions for the roster size in the manifest."""
    sessions = {row["session"] for row in rows}
    roster = next((row["rows"] for row in rows if row["endpoint"] == "drivers" and
                   row["driver"] == 0 and row["status"] == "ready"), None)
    if len(sessions) != 1 or not roster:
        return False
    ready = {kind: {row["driver"] for row in rows if row["driver"] > 0 and
                    row["endpoint"] == kind and row["status"] == "ready" and row["rows"]}
             for kind in REQUIRED}
    return len(ready["car_data"]) == roster and ready["car_data"] == ready["location"]


def source_cache_path(root, row):
    proof = json.loads(row["provenance"])
    url = proof[0]["url"]
    name = hashlib.sha256(url.encode()).hexdigest() + ".json"
    return root / "cache" / "openf1" / name


def source_fingerprint(root, rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(dict(row), sort_keys=True).encode())
        if row["status"] != "ready":
            continue
        try:
            attrs = source_cache_path(root, row).stat()
            digest.update(f"{attrs.st_size}:{attrs.st_mtime_ns}".encode())
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            digest.update(b"missing-or-invalid")
    return digest.hexdigest()


def index_usable(path):
    """Reject an index missing any dense cache partition or containing partial timestamps."""
    if not path.is_file():
        return False
    with closing(open_read(path)) as db:
        return db.execute(
            "SELECT count(*) FROM partitions "
            "WHERE endpoint IN ('car_data','location') AND state<>'ready'"
        ).fetchone()[0] == 0


def matches_manually_built_index(root, target, rows):
    """Adopt existing usable indexes while requiring a current source snapshot."""
    try:
        if not index_usable(target):
            return False
        with closing(open_read(target)) as db:
            identity = db.execute("SELECT * FROM identity").fetchone()
            indexed = {(r["endpoint"], r["driver"]): r
                       for r in db.execute("SELECT * FROM partitions")}
        if identity is None or any(identity[key] != rows[0][key] for key in ("season", "round", "session")):
            return False
        published = datetime.fromisoformat(identity["built_at"])
        publication_time = target.stat().st_mtime
        if len(indexed) != len(rows):
            return False
        for source in rows:
            part = indexed[source["endpoint"], source["driver"]]
            if (datetime.fromisoformat(source["updated_at"]) > published
                    or part["source_count"] != source["rows"]):
                return False
            if source["status"] == "ready":
                if (source_cache_path(root, source).stat().st_mtime > publication_time
                        or part["state"] not in {"ready", "partial_timestamps"}
                        or json.loads(part["provenance"]) != json.loads(source["provenance"])):
                    return False
            elif source["status"] != part["state"]:
                return False
        return True
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, sqlite3.Error):
        return False


def run_cycle(root, state, *, limit=2, min_free_gib=10, retry_failed=False):
    store = root / "data"
    manifest_path = store / "archive.sqlite"
    if not manifest_path.is_file():
        return 0
    with closing(open_read(manifest_path)) as manifest:
        groups = defaultdict(list)
        for row in manifest.execute(
            "SELECT * FROM partitions ORDER BY season,round,session,endpoint,driver"
        ):
            groups[row["season"], row["round"]].append(row)
    state_path = store / "processing-state.json"
    processed = 0
    for (season, round_number), rows in groups.items():
        if processed >= limit:
            break
        if not eligible(rows):
            continue
        free = os.statvfs(store)
        if free.f_bavail * free.f_frsize < min_free_gib * (1024 ** 3):
            break
        key = f"{season}-{round_number}"
        target = store / f"{season}_{round_number}_analysis.sqlite"
        fingerprint = source_fingerprint(root, rows)
        previous = state.get(key, {})
        if previous.get("fingerprint") == fingerprint:
            if previous.get("status") == "ready" and target.is_file():
                continue
            if previous.get("status") == "failed" and not retry_failed:
                continue
        if matches_manually_built_index(root, target, rows):
            state[key] = {"fingerprint": fingerprint, "status": "ready", "adopted": True,
                          "bytes": target.stat().st_size, "finished_at": utc_now()}
            atomic_write(state_path, state)
            continue
        entry = {"fingerprint": fingerprint, "status": "building", "started_at": utc_now()}
        state[key] = entry
        atomic_write(state_path, state)
        processed += 1
        try:
            with tempfile.TemporaryDirectory(prefix=".processing-", dir=store) as scratch:
                staged = build(season, round_number, root=root, target=Path(scratch) / "index.sqlite")
                if not index_usable(staged):
                    raise ValueError("Dense source coverage failed index checks")
                with closing(open_read(manifest_path)) as manifest:
                    observed_rows = manifest.execute(
                        "SELECT * FROM partitions WHERE season=? AND round=? "
                        "ORDER BY season,round,session,endpoint,driver",
                        (season, round_number)).fetchall()
                if source_fingerprint(root, observed_rows) != fingerprint:
                    raise ValueError("Source checkpoint or cache changed during processing")
                os.replace(staged, target)
                entry.update(status="ready", bytes=target.stat().st_size)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            entry.update(status="failed", error=str(exc))
        finally:
            entry["finished_at"] = utc_now()
            atomic_write(state_path, state)
        print(key, entry["status"], entry.get("error", ""), flush=True)
    return processed


def run(root, *, watch, interval, limit, min_free_gib, retry_failed):
    store = root / "data"
    store.mkdir(parents=True, exist_ok=True)
    with (store / "processing.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = store / "processing-state.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        heartbeat = store / "processing-worker.json"
        stopped = threading.Event()
        started = utc_now()

        def pulse(status):
            atomic_write(heartbeat, {"worker": "race_index_processing", "status": status,
                                     "pid": os.getpid(), "started_at": started,
                                     "heartbeat_at": utc_now()})

        def keepalive():
            while not stopped.wait(15):
                pulse("running")

        pulse("running")
        thread = threading.Thread(target=keepalive, daemon=True)
        thread.start()
        status = "completed"
        try:
            while True:
                run_cycle(root, state, limit=limit, min_free_gib=min_free_gib, retry_failed=retry_failed)
                retry_failed = False
                if not watch:
                    break
                time.sleep(interval)
        except BaseException:
            status = "interrupted"
            raise
        finally:
            stopped.set()
            thread.join()
            pulse(status)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--watch", action="store_true")
    cli.add_argument("--interval", type=int, default=120)
    cli.add_argument("--limit", type=int, default=2, help="Maximum builds per cycle")
    cli.add_argument("--min-free-gib", type=int, default=10)
    cli.add_argument("--retry-failed", action="store_true")
    args = cli.parse_args()
    if args.interval < 15 or args.limit < 1 or args.min_free_gib < 1:
        cli.error("interval >= 15, limit >= 1 and min-free-gib >= 1 are required")
    try:
        run(args.root, watch=args.watch, interval=args.interval, limit=args.limit,
            min_free_gib=args.min_free_gib, retry_failed=args.retry_failed)
    except BlockingIOError:
        cli.exit(1, "An index processing worker already holds the lock.\n")


if __name__ == "__main__":
    main()
