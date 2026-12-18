"""Materialize only permitted race data for the workstation."""
from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb

from apex.db.workstation_archive import MANIFEST_VERSION, TABLES, permitted_race, telemetry_file

DEVELOPMENT_RACES = "season BETWEEN 2022 AND 2025 AND round_number BETWEEN 1 AND 24 AND (season < 2025 OR round_number <= 22)"
SESSIONS = ("R", "Q", "S", "SQ", "FP1", "FP2", "FP3")


def geometry_for(connection, circuit_id, season):
    rows = connection.execute("""
        SELECT layout_version, source, geometry_json, corners_json
          FROM circuits_registry
         WHERE circuit_id = ? AND season_from <= ? AND season_to >= ?
           AND source <> 'telemetry_sampled_racing_line' AND length(geometry_json) > 2
         ORDER BY season_from DESC, season_to ASC, layout_version
        """, (circuit_id, season, season)).fetchall()
    if not rows:
        return None
    version, source, geometry, corners = rows[0]
    return {
        "layout": version, "geometrySource": source,
        "geometry": json.loads(geometry), "corners": json.loads(corners or "[]"),
        "cornerAssignmentsVerified": False,
    }


def snapshot(source: Path, output: Path):
    if output.exists():
        raise FileExistsError(f"Snapshot directory already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".apex-workstation-", dir=output.parent) as stage:
        root = Path(stage) / "snapshot"
        root.mkdir()
        with closing(duckdb.connect(str(source / "apex_analytical.duckdb"), read_only=True)) as original, \
                closing(duckdb.connect(str(root / "workstation.duckdb"))) as target:
            race_rows = original.execute(f"""
                SELECT season, round_number, race_name, circuit_id, race_date
                FROM races WHERE {DEVELOPMENT_RACES} ORDER BY season DESC, round_number
            """).fetchall()
            if not race_rows:
                raise ValueError("No eligible race metadata is available")
            for table in TABLES:
                if table == "races":
                    frame = original.execute(f"SELECT * FROM races WHERE {DEVELOPMENT_RACES}").df()
                else:
                    # Filter valid identifiers against the permitted race calendar before exporting rows.
                    frame = original.execute(f"""
                        SELECT data.* FROM {table} data
                        JOIN (SELECT season, round_number FROM races WHERE {DEVELOPMENT_RACES}) r
                        USING (season, round_number)
                    """).df()
                target.register("development_rows", frame)
                target.execute(f"CREATE TABLE {table} AS SELECT * FROM development_rows")
                target.unregister("development_rows")
        races = []
        sqlite_path = (source / "apex_ops.db").resolve()
        with closing(sqlite3.connect(sqlite_path.as_uri() + "?mode=ro", uri=True)) as layouts, \
                closing(duckdb.connect()) as partitions:
            for season, round_number, name, circuit, date in race_rows:
                if not permitted_race(season, round_number):
                    continue
                available = []
                for session in SESSIONS:
                    archive_file = telemetry_file(source / "parquet", season, round_number, session)
                    if archive_file.is_file():
                        destination = telemetry_file(root, season, round_number, session)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        copied = partitions.execute("""
                            COPY (
                                SELECT * FROM read_parquet(?, hive_partitioning=false)
                                WHERE season = ? AND round_number = ? AND session_code = ?
                            ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)
                        """, [str(archive_file), season, round_number, session, str(destination)]).fetchone()[0]
                        if copied:
                            available.append(session)
                        else:
                            destination.unlink()
                registration = geometry_for(layouts, circuit, season)
                races.append({
                    "season": season, "round_number": round_number, "name": name,
                    "circuit_id": circuit, "date": date, "telemetry_sessions": available,
                    "registration": registration,
                })
        (root / "manifest.json").write_text(json.dumps({"version": MANIFEST_VERSION, "races": races}))
        root.rename(output)
    return len(races)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(f"Prepared {snapshot(args.source, args.output)} development races")
