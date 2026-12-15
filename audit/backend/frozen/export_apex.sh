#!/bin/sh
# Export the committed project and live aggregate counts without writing to live stores.
set -eu
cd "$(dirname "$0")"
exec python3 - "${APEX_EXPORT_DIR:-$HOME/Downloads}" <<'PY'
import collections
import datetime
import io
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from contextlib import closing

destination = pathlib.Path(sys.argv[1]).expanduser()
destination.mkdir(parents=True, exist_ok=True)
state = destination / ".apex-last-export"
def git(*args):
    return subprocess.check_output(["git", *args])

head = git("rev-parse", "HEAD").decode().strip()
previous = state.read_text().strip() if state.exists() else ""
valid_previous = len(previous) == 40 and all(c in "0123456789abcdef" for c in previous)
if valid_previous:
    valid_previous = subprocess.run(
        ["git", "merge-base", "--is-ancestor", previous, head],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ).returncode == 0
changes = git("log", "--oneline", previous + ".." + head if valid_previous else head).decode()
if valid_previous and not changes:
    changes = "No new commits since the previous export.\n"
now = datetime.datetime.now(datetime.timezone.utc)
coverage = {"captured_at": now.isoformat(), "jolpica": None, "openf1": None}

def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5))

catalog = pathlib.Path(os.environ.get("APEX_DATA_DIR", "backend/data")) / "apex.sqlite"
if catalog.is_file():
    with readonly(catalog) as db:
        db.execute("BEGIN")
        data = {}
        circuits = set()
        for season, body in db.execute("SELECT season, body FROM races ORDER BY season"):
            race = json.loads(body)
            counts = data.setdefault(season, collections.Counter())
            counts["races"] += 1
            counts["results"] += len(race.get("Results", []))
            circuit = race.get("Circuit", {}).get("circuitId")
            if circuit:
                circuits.add(circuit)
        for season, kind, body in db.execute("SELECT season, kind, body FROM details"):
            records = json.loads(body)
            counts = data.setdefault(season, collections.Counter())
            if kind == "laps":
                counts["driver_lap_rows"] += sum(len(lap.get("Timings", [])) for lap in records)
            elif kind == "pitStops":
                counts["pit_stop_rows"] += len(records)
        coverage["jolpica"] = {"circuits": len(circuits), "seasons": data}
manifest = pathlib.Path("research/data/archive.sqlite")
if manifest.is_file():
    with readonly(manifest) as db:
        coverage["openf1"] = [
            dict(season=season, endpoint=endpoint, status=status, partitions=n, rows=rows)
            for season, endpoint, status, n, rows in db.execute(
                "SELECT season, endpoint, status, count(*), sum(rows) FROM partitions "
                "GROUP BY season, endpoint, status ORDER BY season, endpoint, status")
        ]

# Source roots and explicit handover artifacts form the reviewed export surface.
# Only the attributed Jolpica sample is cleared for this portable export.
roots = {"backend", "frontend", "research"}
excluded = {".venv", "venv", "data", "cache", "node_modules", "dist", "__pycache__"}
suffixes = {".py", ".sh", ".js", ".jsx", ".ts", ".tsx", ".css", ".html", ".md", ".sql", ".toml"}
allowed_json = {"frontend/package.json", "frontend/package-lock.json",
                "handover/samples/bahrain_laps.json"}
prefix = "APEX-Intelligence/"

def allowed(name):
    p = pathlib.PurePosixPath(name)
    if p.name.startswith(".") or any(part in excluded or part.startswith(".") for part in p.parts):
        return False
    if any(word in p.name.lower() for word in ("credential", "secret", "token")):
        return False
    if name in allowed_json or name in {"requirements.txt", "export_apex.sh", "start.sh"}:
        return True
    if len(p.parts) == 1:
        return p.suffix == ".md"
    return (p.parts[0] in roots and p.suffix in suffixes
            or p.parts[0] == "frontend_contracts" and p.suffix in {".md", ".yaml", ".json"}
            or p.parts[:2] == ("handover", "schema") and p.suffix == ".sql")

top_level = git("ls-tree", "--name-only", head).decode().splitlines()
phase = next((str(n) for n in (4, 3, 2) if f"PHASE_{n}_SUMMARY.md" in top_level), "2")
archive = destination / f"APEX_Phase_{phase}_{now:%Y%m%dT%H%M%S%fZ}.zip"
with tempfile.TemporaryDirectory(prefix=".apex-export-", dir=destination) as tmp:
    draft = pathlib.Path(tmp) / "export.zip"
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", head))) as src, \
         zipfile.ZipFile(draft, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for entry in src.infolist():
            if not entry.is_dir() and allowed(entry.filename):
                if entry.file_size > 2_000_000:
                    raise SystemExit(f"Refusing oversized export member: {entry.filename}")
                out.writestr(prefix + entry.filename, src.read(entry))
        out.writestr(prefix + "handover/coverage.json", json.dumps(coverage, indent=2) + "\n")
        out.writestr(prefix + "EXPORT_STATUS.md",
                     f"# Export status\n\nUTC: {now.isoformat()}\n\nCommit: `{head}`\n\n"
                     "See PROJECT_STATUS.md and PHASE_2_SUMMARY.md for implementation status. "
                     "Null coverage means the corresponding live store was absent. "
                     "Coverage is a local aggregate snapshot and may include ongoing ingestion.\n\n"
                     f"## Changes since {previous if valid_previous else 'the start of history'}\n\n"
                     f"```text\n{changes}```\n")
    with zipfile.ZipFile(draft) as check:
        failure = check.testzip()
        if failure:
            raise SystemExit(f"ZIP integrity check failed: {failure}")
    os.replace(draft, archive)
    marker = pathlib.Path(tmp) / "last-export"
    marker.write_text(head + "\n")
    os.replace(marker, state)
size = archive.stat().st_size
if size >= 10_000_000:
    print("Archive exceeds the 10 MB target.", file=sys.stderr)
print(f"{archive} ({size:,} bytes, integrity verified)")
PY
