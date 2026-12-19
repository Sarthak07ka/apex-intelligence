from __future__ import annotations

from io import StringIO
import json

import duckdb

from scripts.audit_workstation_coverage import audit_partition, coverage, source_inventory


def test_development_channel_audit_counts_actual_rows_independently(tmp_path):
    path = tmp_path / "part.parquet"
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE telemetry (season INTEGER, round_number INTEGER, session_code VARCHAR,
                driver_code VARCHAR, lap_number INTEGER, session_time_s DOUBLE,
                distance_m DOUBLE, x DOUBLE, y DOUBLE, brake BOOLEAN, provenance_source VARCHAR);
            INSERT INTO telemetry VALUES
                (2025, 4, 'R', 'AAA', 3, 100, 10, 1, 2, false, 'pos'),
                (2025, 4, 'R', 'AAA', 3, 100, 11, 1, 2, NULL, 'car'),
                (2025, 4, 'R', 'AAA', 3, 102, 40, NULL, 2, true, 'pos'),
                (2025, 4, 'R', 'BBB', 1, -1, 0, 0, 0, true, 'car_pos'),
                (2025, 23, 'R', 'FOREIGN', 1, 100, 20, 1, 2, true, 'pos');
        """)
        db.execute("COPY telemetry TO ?", [str(path)])
        detail = StringIO()
        result = audit_partition(db, path, (2025, 4, "R"), {("AAA", 3), ("CCC", 2)},
                                 temporal=True, detail=detail)
    assert result["rows"] == 4
    assert result["channels_present"]["brake"] == 3
    assert result["channels_present"]["speed_kmh"] == 0
    assert "speed_kmh" in result["channels_absent_from_schema"]
    assert result["channels_present"]["position_xy"] == 3
    assert result["channels_present"]["timed_position_from_position_stream"] == 1
    assert result["trace_catalogue_driver_laps"] == 1
    assert result["metadata_driver_laps"] == 2
    assert result["metadata_driver_laps_with_trace"] == 1
    assert result["repeated_driver_lap_timestamp_rows"] == 1
    assert result["distance_aligned_sampling"] == {
        "positive_intervals": 1, "median_positive_interval_s": 2.0, "gaps_above_trace_cutoff": 1,
    }
    rows = list(map(json.loads, detail.getvalue().splitlines()))
    assert [row["driver_code"] for row in rows] == ["AAA", "BBB", "CCC"]
    assert rows[-1]["lap_metadata"] and rows[-1]["rows"] == 0


def test_inventory_does_not_open_partition_contents_or_follow_links(tmp_path):
    source = tmp_path / "source"
    kept = source / "season=2025" / "round=23" / "R.parquet"
    kept.parent.mkdir(parents=True)
    kept.write_text("Invalid data would fail if this inventory opened a Parquet reader")
    escape = tmp_path / "elsewhere.parquet"
    escape.write_text("this partition escapes the directory")
    (kept.parent / "Q.parquet").symlink_to(escape)
    (kept.parent / "practice.parquet").write_text("not a supported session")
    assert source_inventory(source) == {(2025, 23, "R")}


def test_coverage_rejects_an_archive_database_resolving_outside_snapshot(tmp_path):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "manifest.json").write_text(json.dumps({"version": 1, "races": []}))
    outside = tmp_path / "outside.duckdb"
    outside.write_text("Do not open")
    (snapshot / "workstation.duckdb").symlink_to(outside)
    try:
        coverage(snapshot)
    except ValueError as error:
        assert "resolves outside" in str(error)
    else:
        raise AssertionError("Audit accepted an escaping database path")
