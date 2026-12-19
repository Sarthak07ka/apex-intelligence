"""Audit stored channel and analytical coverage inside an isolated development snapshot.

The optional source inventory reads partition filenames only. No source Parquet
or database is opened. All observations come from manifest-allowlisted snapshot
partitions and row identity is checked in SQL.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

import duckdb

from apex.db.workstation_archive import WorkstationArchive, permitted_race

SESSION_CODES = ("R", "Q", "S", "SQ", "FP1", "FP2", "FP3")
REQUIRED = {"season", "round_number", "session_code", "driver_code", "lap_number"}
NUMERIC_CHANNELS = (
    "session_time_s", "distance_m", "speed_kmh", "throttle_pct", "gear", "rpm", "drs", "x", "y", "z",
)
CHANNELS = (*NUMERIC_CHANNELS, "brake", "position_xy", "timed_position_from_position_stream")
CHANNEL_SQL = {
    **{name: f"isfinite({name})" for name in NUMERIC_CHANNELS},
    "brake": "brake IS NOT NULL",
    "position_xy": "isfinite(x) AND isfinite(y)",
    "timed_position_from_position_stream": (
        "session_time_s >= 0 AND isfinite(session_time_s) AND isfinite(x) AND isfinite(y) "
        "AND provenance_source IN ('pos','car_pos')"
    ),
}
KNOWN_COMPOUNDS = "('SOFT','MEDIUM','HARD','INTERMEDIATE','WET')"
MAX_TRACE_TIME_GAP = 1.5


def dict_rows(result):
    return [dict(zip([column[0] for column in result.description], row)) for row in result.fetchall()]


def source_inventory(root: Path):
    """Group canonical files without opening source data or following symbolic links."""
    if not root.is_dir():
        raise FileNotFoundError("Source telemetry partition directory does not exist")
    found = set()
    for path in root.glob("season=*/round=*/*.parquet"):
        if any(part.is_symlink() for part in (path, path.parent, path.parent.parent)) or not path.is_file():
            continue
        season = re.fullmatch(r"season=(20[0-9]{2})", path.parent.parent.name)
        round_number = re.fullmatch(r"round=(0[1-9]|[1-9][0-9])", path.parent.name)
        if season and round_number and path.stem in SESSION_CODES:
            found.add((int(season[1]), int(round_number[1]), path.stem))
    return found


def audit_partition(connection, path: Path, identity, matched_laps, *, temporal=False, detail=None):
    schema = {row[0] for row in connection.execute(
        "DESCRIBE SELECT * FROM read_parquet(?, hive_partitioning=false)", [str(path)]
    ).fetchall()}
    if missing := REQUIRED - schema:
        return {"status": "INCOMPATIBLE_PARTITION", "missing_identity_fields": sorted(missing)}
    optional = {
        **{name: "DOUBLE" for name in NUMERIC_CHANNELS},
        "brake": "BOOLEAN",
        "provenance_source": "VARCHAR",
    }
    fields = ", ".join(name if name in schema else f"NULL::{kind} AS {name}" for name, kind in optional.items())
    channel_sql = ", ".join(f"count(*) FILTER (WHERE {condition}) AS {name}"
                            for name, condition in CHANNEL_SQL.items())
    scope = f"""SELECT driver_code, lap_number, {fields}
        FROM read_parquet(?, hive_partitioning=false)
        WHERE season=? AND round_number=? AND session_code=?"""
    params = [str(path), *identity]
    rows = dict_rows(connection.execute(f"""
        WITH eligible AS ({scope})
        SELECT grouping(driver_code) AS driver_group, grouping(provenance_source) AS source_group,
               driver_code, lap_number, provenance_source, count(*) AS rows,
               count(*) FILTER (WHERE session_time_s < 0) AS negative_session_time_rows,
               count(DISTINCT session_time_s) FILTER (WHERE isfinite(session_time_s)) AS distinct_finite_times,
               count(*) FILTER (WHERE isfinite(session_time_s) AND isfinite(distance_m)) AS trace_candidate_rows,
               count(DISTINCT distance_m) FILTER
                   (WHERE isfinite(session_time_s) AND isfinite(distance_m)) AS distinct_trace_distances,
               {channel_sql}
        FROM eligible GROUP BY GROUPING SETS ((), (driver_code,lap_number), (provenance_source))
        """, params))
    total = next(row for row in rows if row["driver_group"] and row["source_group"])
    if not total["rows"]:
        return {"status": "NO_MATCHING_ROWS", "rows": 0}
    sources = {row["provenance_source"] or "(unreported)": row["rows"]
               for row in rows if not row["source_group"]}
    by_lap = {(row["driver_code"], row["lap_number"]): row for row in rows
              if not row["driver_group"] and row["driver_code"] and (row["lap_number"] or 0) > 0}
    trace_laps = {key for key, row in by_lap.items()
                  if 2 <= row["trace_candidate_rows"] <= 3000 and row["distinct_trace_distances"] >= 2}
    position_laps = {key for key, row in by_lap.items() if row["timed_position_from_position_stream"]}
    repeated_lap_timestamps = sum(row["session_time_s"] - row["distinct_finite_times"] for row in by_lap.values())
    result = {
        "status": "PRESENT",
        "rows": total["rows"],
        "bytes": path.stat().st_size,
        "channels_present": {key: total[key] for key in CHANNELS},
        "channels_absent_from_schema": sorted(set(optional) - schema),
        "provenance_rows": dict(sorted(sources.items())),
        "negative_session_time_rows": total["negative_session_time_rows"],
        "driver_codes_in_numbered_laps": len({driver for driver, _ in by_lap}),
        "driver_codes_with_trace_laps": len({driver for driver, _ in trace_laps}),
        "driver_codes_with_position_laps": len({driver for driver, _ in position_laps}),
        "numbered_driver_laps": len(by_lap),
        "trace_catalogue_driver_laps": len(trace_laps),
        "driver_laps_with_timed_position": len(position_laps),
        "metadata_driver_laps": len(matched_laps),
        "metadata_driver_laps_with_trace": len(matched_laps & trace_laps),
        "metadata_driver_laps_with_timed_position": len(matched_laps & position_laps),
        "repeated_driver_lap_timestamp_rows": repeated_lap_timestamps,
    }
    if temporal:
        result["distance_aligned_sampling"] = dict_rows(connection.execute(f"""
            WITH eligible AS ({scope}), intervals AS (
                SELECT session_time_s - lag(session_time_s) OVER (
                    PARTITION BY driver_code, lap_number ORDER BY session_time_s
                ) AS delta_s
                FROM eligible
                WHERE driver_code IS NOT NULL AND lap_number > 0
                  AND isfinite(session_time_s) AND isfinite(distance_m)
            )
            SELECT count(*) FILTER(WHERE delta_s > 0) AS positive_intervals,
                   round(median(delta_s) FILTER(WHERE delta_s > 0), 6) AS median_positive_interval_s,
                   count(*) FILTER(WHERE delta_s > ?) AS gaps_above_trace_cutoff
            FROM intervals
            """, [*params, MAX_TRACE_TIME_GAP]))[0]
    if detail is not None:
        for driver, lap in sorted(by_lap.keys() | matched_laps):
            row = by_lap.get((driver, lap))
            detail.write(json.dumps({
                "season": identity[0], "round_number": identity[1], "session": identity[2],
                "driver_code": driver, "lap_number": lap, "lap_metadata": (driver, lap) in matched_laps,
                "rows": row["rows"] if row else 0,
                "channels_present": {key: row[key] for key in CHANNELS} if row else {},
                "trace_catalogue_eligible": (driver, lap) in trace_laps,
                "has_timed_position": (driver, lap) in position_laps,
            }, sort_keys=True) + "\n")
    return result


def declared_sessions(connection, scope_param):
    queries = {
        "sessions": "season, round_number, session_code, status, source",
        "results": """season, round_number, session_code, count(*) AS rows,
                      count(DISTINCT driver_code) AS drivers, count(points) AS points_rows""",
        "laps": f"""season, round_number, session_code, count(*) AS rows,
             count(*) FILTER (WHERE isfinite(lap_time_ms) AND lap_time_ms>0) AS lap_time_rows,
             count(*) FILTER (WHERE compound IN {KNOWN_COMPOUNDS}) AS known_compound_rows,
             count(*) FILTER (WHERE isfinite(tyre_life) AND tyre_life>=0) AS tyre_age_rows,
             count(*) FILTER (WHERE isfinite(interval_s) AND interval_s>=0) AS interval_rows""",
        "weather": """season, round_number, session_code, count(*) AS rows,
                      count(*) FILTER (WHERE isfinite(event_time_s) AND isfinite(track_temp_c)) AS timed_track_temperature_rows""",
        "race_control": """season, round_number, session_code, count(*) AS rows,
                      count(*) FILTER (WHERE isfinite(event_time_s) AND message IS NOT NULL) AS timed_message_rows""",
    }
    result = defaultdict(dict)
    for name, columns in queries.items():
        table = "session_results" if name == "results" else name
        group_by = "" if name == "sessions" else " GROUP BY season, round_number, session_code"
        for row in dict_rows(connection.execute(
            f"""SELECT {columns} FROM {table}
                WHERE season*100+round_number IN (SELECT unnest(?::INTEGER[]))
                {group_by}""", [scope_param],
        )):
            key = (row.pop("season"), row.pop("round_number"), row.pop("session_code"))
            result[key][name] = row
    return result


def analytical_rows(connection, scope_param):
    result = defaultdict(dict)
    for table in ("competitive_encounters", "overtakes", "incidents"):
        for season, round_number, count, timed, corner in connection.execute(f"""
            SELECT season, round_number, count(*), count(*) FILTER(WHERE isfinite({
               "start_time_s" if table == "competitive_encounters" else "event_time_s"
            })), count({
               "origin_corner" if table == "competitive_encounters" else
               "completion_corner" if table == "overtakes" else "corner_number"
            })
            FROM {table} WHERE season*100+round_number IN (SELECT unnest(?::INTEGER[]))
            GROUP BY season, round_number
            """, [scope_param],
        ).fetchall():
            result[season, round_number][table] = {"rows": count, "timed_rows": timed, "corner_label_rows": corner}
    return result


def coverage(snapshot: Path, *, source=None, temporal=False, detail=None):
    archive = WorkstationArchive(snapshot)
    if not archive.db_path.resolve().is_relative_to(archive.root):
        raise ValueError("Workstation database resolves outside the isolated snapshot")
    if not archive.races:
        raise ValueError("No eligible races in the snapshot manifest")
    scope = sorted(season*100+round_number for season, round_number in archive.races)
    race_rows = []
    with closing(duckdb.connect(str(archive.db_path), read_only=True)) as connection:
        connection.execute("SET threads=2")
        metadata = declared_sessions(connection, scope)
        events = analytical_rows(connection, scope)
        lap_keys = defaultdict(set)
        for season, round_number, session, driver_code, lap_number in connection.execute("""
            SELECT DISTINCT season, round_number, session_code, driver_code, lap_number FROM laps
            WHERE season*100+round_number IN (SELECT unnest(?::INTEGER[])) AND driver_code IS NOT NULL AND lap_number > 0
            """, [scope],
        ).fetchall():
            lap_keys[season, round_number, session].add((driver_code, lap_number))
        for (season, round_number), race in sorted(archive.races.items()):
            sessions = sorted({*race.get("telemetry_sessions", []),
                               *(key[2] for key in metadata if key[:2] == (season, round_number))} & set(SESSION_CODES))
            registration = race.get("registration")
            record = {"season": season, "round_number": round_number, "race": race["name"],
                      "registration": {
                          "layout": registration["layout"], "source": registration["geometrySource"],
                          "corners_verified": registration.get("cornerAssignmentsVerified") is True,
                          "labelled_corners": len(registration.get("corners", [])),
                      } if registration else None,
                      "race_analyses": events.get((season, round_number), {}), "sessions": {}}
            for session in sessions:
                key = (season, round_number, session)
                path = archive.partition(*key)
                scoped = record["sessions"][session] = metadata.get(key, {})
                if path:
                    scoped["telemetry"] = audit_partition(
                        connection, path, key, lap_keys[key], temporal=temporal, detail=detail,
                    )
                else:
                    scoped["telemetry"] = {"status": "NOT_AVAILABLE"}
            race_rows.append(record)

    summary = {}
    inventory = source_inventory(source.resolve()) if source else None
    for season in sorted({row["season"] for row in race_rows} | ({row[0] for row in inventory} if inventory else set())):
        races = [row for row in race_rows if row["season"] == season]
        session_records = [session for race in races for session in race["sessions"].values()]
        race_records = [race["sessions"].get("R", {}) for race in races]
        scoped = [s["telemetry"] for s in session_records if s["telemetry"]["status"] == "PRESENT"]
        channels = Counter()
        sources = Counter()
        for record in scoped:
            channels.update(record["channels_present"])
            sources.update(record["provenance_rows"])
        totals = summary[str(season)] = {
            "workstation_catalogued_races": len(races),
            "registered_layouts_per_race": sum(row["registration"] is not None for row in races),
            "catalogued_session_types": dict(sorted(Counter(code for race in races for code, session in race["sessions"].items()
                                                            if "sessions" in session).items())),
            "results_session_types": dict(sorted(Counter(code for race in races for code, session in race["sessions"].items()
                                                if "results" in session).items())),
            "telemetry_session_types": dict(sorted(Counter(code for race in races for code, session in race["sessions"].items()
                                                            if session["telemetry"]["status"] == "PRESENT").items())),
            "races_with_race_control_rows": sum("race_control" in s for s in race_records),
            "races_with_weather_rows": sum("weather" in s for s in race_records),
            "race_lap_metadata_rows": sum(s.get("laps", {}).get("rows", 0) for s in race_records),
            "race_lap_metadata_known_compound_rows": sum(s.get("laps", {}).get("known_compound_rows", 0) for s in race_records),
            "telemetry_rows": sum(s["rows"] for s in scoped),
            "channels_present": dict(sorted(channels.items())),
            "provenance_rows": dict(sorted(sources.items())),
            "trace_catalogue_driver_laps": sum(s["trace_catalogue_driver_laps"] for s in scoped),
            "metadata_driver_laps": sum(s["metadata_driver_laps"] for s in scoped),
            "metadata_driver_laps_with_trace": sum(s["metadata_driver_laps_with_trace"] for s in scoped),
            "metadata_driver_laps_with_timed_position": sum(s["metadata_driver_laps_with_timed_position"] for s in scoped),
            "repeated_driver_lap_timestamp_rows": sum(s["repeated_driver_lap_timestamp_rows"] for s in scoped),
        }
        if inventory is not None:
            totals["source_partition_path_counts"] = dict(sorted(Counter(code for year, _, code in inventory if year == season).items()))
            totals["source_outside_scope_path_counts"] = dict(sorted(Counter(
                code for year, number, code in inventory if year == season and not permitted_race(year, number)
            ).items()))
        if temporal and scoped:
            sampling = [row["distance_aligned_sampling"] for row in scoped]
            intervals = [row["median_positive_interval_s"] for row in sampling
                         if row["median_positive_interval_s"] is not None]
            totals["sampling"] = {
                "median_of_partition_median_interval_s": median(intervals) if intervals else None,
                "positive_intervals": sum(row["positive_intervals"] for row in sampling),
                "gaps_above_trace_cutoff": sum(row["gaps_above_trace_cutoff"] for row in sampling),
                "negative_session_time_rows": sum(row["negative_session_time_rows"] for row in scoped),
            }
        totals["observation_status"] = "WORKSTATION_SCOPE" if races else "NO_WORKSTATION_SCOPE"

    return {
        "schema_version": 1,
        "snapshot_manifest_sha256": sha256((archive.root / "manifest.json").read_bytes()).hexdigest(),
        "scope": {
            "observations": "Manifest-allowlisted 2022–2024 and 2025 R01–R22 only",
            "outside_scope": "Source canonical partition path counts only. Outside-scope files or stores were not opened.",
            "stored_channel_counts": "Finite stored numeric values (non-null for brake). Aligned or interpolated values may be present. This is not a count of direct measurements.",
            "trace_catalogue": "At least two distinct finite distances with finite time and no more than 3000 such rows.",
            "timed_position": "At least one non-negative timestamp with finite X/Y and pos or car_pos provenance. Interpolation and conflict selection can reduce usable positions.",
            "race_analyses": "Counts of stored detector results and incident records, not independent adjudication. Absent results for a race do not establish zero events.",
            "layout_registration": "Registration exists for the race season. It may repeat across races and is not independent corner verification.",
            "sampling_gap_cutoff_s": MAX_TRACE_TIME_GAP if temporal else None,
        },
        "seasons": summary,
        "declared_qualifying_missing_results": [
            {"season": row["season"], "round_number": row["round_number"], "race": row["race"]}
            for row in race_rows if "sessions" in row["sessions"].get("Q", {})
            and "results" not in row["sessions"]["Q"]
        ],
        "races": race_rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--source-partitions", type=Path, help="Optional telemetry root for a path-only inventory")
    parser.add_argument("--temporal", action="store_true", help="Measure sorted within-driver/lap positive intervals")
    parser.add_argument("--lap-detail", type=Path, help="Write scoped driver/lap rows to a separate JSONL file")
    parser.add_argument("--output", type=Path, help="Write the JSON report to this path")
    parser.add_argument("--summary", action="store_true", help="Omit per-race detail in the JSON report")
    args = parser.parse_args()
    protected_roots = [args.snapshot.resolve()]
    if args.source_partitions:
        protected_roots.append(args.source_partitions.resolve())
    for output_path in (args.lap_detail, args.output):
        if output_path and any(output_path.resolve().is_relative_to(root) for root in protected_roots):
            parser.error("Write audit artifacts outside the archive and source partition directories")
    if args.lap_detail:
        with args.lap_detail.open("x") as detail:
            report = coverage(args.snapshot, source=args.source_partitions, temporal=args.temporal, detail=detail)
    else:
        report = coverage(args.snapshot, source=args.source_partitions, temporal=args.temporal)
    if args.summary:
        del report["races"]
    encoded = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x") as output:
            output.write(encoded)
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
