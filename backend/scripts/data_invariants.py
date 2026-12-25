#!/usr/bin/env python3
"""Read-only DuckDB + SQLite scientific & data-integrity invariant checker.

Exits non-zero when any invariant fails unless ``--warn-only`` is supplied.
Always prints a structured JSON report to stdout.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from apex.config import settings
from apex.v2_interfaces import HashChainedLedger


def _table_exists(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
        [table],
    ).fetchone()
    return bool(row and row[0] > 0)


def _parquet_exists(parquet_dir: Path, season: int, round_number: int) -> bool:
    return (parquet_dir / "telemetry" / f"season={season}" / f"round={round_number}" / "R.parquet").is_file()


def check_invariants(
    duckdb_path: Path,
    sqlite_path: Path,
    parquet_dir: Path | None = None,
) -> Dict[str, Any]:
    """Evaluate all 8 read-only invariants and return a JSON-serializable report."""
    pq_dir = Path(parquet_dir) if parquet_dir is not None else duckdb_path.parent / "parquet"
    checks: List[Dict[str, Any]] = []

    def _add(check_id: str, name: str, violations: int, detail: str, sample: Any = None, skipped: bool = False) -> None:
        checks.append(
            {
                "id": check_id,
                "name": name,
                "status": "SKIPPED" if skipped else ("PASS" if violations == 0 else "FAIL"),
                "violations": int(violations),
                "detail": detail,
                "sample": sample if sample else [],
            }
        )

    if not duckdb_path.is_file():
        _add("INV-00", "DuckDB file exists", 1, f"DuckDB file not found: {duckdb_path}")
        return {
            "passed": False,
            "duckdb_path": str(duckdb_path),
            "sqlite_path": str(sqlite_path),
            "checks": checks,
            "failed_count": 1,
        }

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        # INV-01: Zero CHEQUERED FLAG rows labeled RED_FLAG_INCIDENT in incidents
        if _table_exists(con, "incidents"):
            rows = con.execute(
                """
                SELECT incident_id, season, round_number, evidence_text
                FROM incidents
                WHERE incident_type = 'RED_FLAG_INCIDENT'
                  AND (UPPER(COALESCE(evidence_text, '')) LIKE '%CHEQUERED%'
                       OR UPPER(COALESCE(evidence_text, '')) LIKE '%CHECKERED%')
                """
            ).fetchall()
            _add(
                "INV-01",
                "Zero CHEQUERED FLAG rows labeled RED_FLAG_INCIDENT",
                len(rows),
                f"{len(rows)} chequered-flag incident(s) misclassified as RED_FLAG_INCIDENT.",
                [list(r) for r in rows[:5]],
            )
        else:
            _add("INV-01", "Zero CHEQUERED FLAG rows labeled RED_FLAG_INCIDENT", 0, "Table 'incidents' absent.", skipped=True)

        # INV-02: Zero dangling encounter_id in overtakes
        if _table_exists(con, "overtakes") and _table_exists(con, "competitive_encounters"):
            rows = con.execute(
                """
                SELECT o.overtake_id, o.encounter_id
                FROM overtakes o
                LEFT JOIN competitive_encounters e ON o.encounter_id = e.encounter_id
                WHERE o.encounter_id IS NOT NULL AND e.encounter_id IS NULL
                """
            ).fetchall()
            _add(
                "INV-02",
                "Zero dangling encounter_id in overtakes",
                len(rows),
                f"{len(rows)} overtake row(s) reference non-existent encounter_id.",
                [list(r) for r in rows[:5]],
            )
        else:
            _add("INV-02", "Zero dangling encounter_id in overtakes", 0, "Tables absent.", skipped=True)

        # INV-03: Zero corner_metrics rows with entry_speed_p50 == 0 or min_speed_p50 > entry/exit + 5
        if _table_exists(con, "corner_metrics"):
            rows = con.execute(
                """
                SELECT season, round_number, circuit_id, corner_number,
                       entry_speed_p50, min_speed_p50, exit_speed_p50
                FROM corner_metrics
                WHERE entry_speed_p50 = 0
                   OR (min_speed_p50 IS NOT NULL AND entry_speed_p50 IS NOT NULL AND min_speed_p50 > entry_speed_p50 + 5.0)
                   OR (min_speed_p50 IS NOT NULL AND exit_speed_p50 IS NOT NULL AND min_speed_p50 > exit_speed_p50 + 5.0)
                """
            ).fetchall()
            _add(
                "INV-03",
                "Physically consistent corner_metrics speeds",
                len(rows),
                f"{len(rows)} corner_metrics row(s) have entry_speed_p50 == 0 or min > entry/exit + 5 km/h.",
                [list(r) for r in rows[:5]],
            )
        else:
            _add("INV-03", "Physically consistent corner_metrics speeds", 0, "Table 'corner_metrics' absent.", skipped=True)

        # INV-04: Zero GENUINE_ON_TRACK overtakes under SC/VSC/red/yellow (2/4/5/6/7)
        if _table_exists(con, "overtakes") and _table_exists(con, "laps"):
            rows = con.execute(
                """
                SELECT DISTINCT o.overtake_id, o.season, o.round_number, o.lap_number, o.attacker, o.defender
                FROM overtakes o
                JOIN laps l
                  ON l.season = o.season
                 AND l.round_number = o.round_number
                 AND l.session_code = 'R'
                 AND l.lap_number IN (o.lap_number - 1, o.lap_number)
                 AND l.driver_code IN (o.attacker, o.defender)
                WHERE o.is_genuine_on_track = TRUE
                  AND regexp_matches(
                      CASE WHEN ends_with(TRIM(COALESCE(l.track_status, '')), '.0')
                           THEN left(TRIM(COALESCE(l.track_status, '')), length(TRIM(COALESCE(l.track_status, ''))) - 2)
                           ELSE TRIM(COALESCE(l.track_status, ''))
                      END,
                      '[24567]'
                  )
                """
            ).fetchall()
            _add(
                "INV-04",
                "Zero GENUINE_ON_TRACK overtakes under SC/VSC/red/yellow",
                len(rows),
                f"{len(rows)} GENUINE_ON_TRACK overtake(s) overlap yellow/SC/VSC/red track_status.",
                [list(r) for r in rows[:5]],
            )
        else:
            _add("INV-04", "Zero GENUINE_ON_TRACK overtakes under SC/VSC/red/yellow", 0, "Tables absent.", skipped=True)

        # INV-05: Zero OPENING_LAP overtakes with corner populated on zero-telemetry races
        if _table_exists(con, "overtakes"):
            rows = con.execute(
                """
                SELECT overtake_id, season, round_number, origin_corner, completion_corner
                FROM overtakes
                WHERE event_class = 'OPENING_LAP'
                  AND (origin_corner IS NOT NULL OR completion_corner IS NOT NULL)
                """
            ).fetchall()
            bad_l1 = [list(r) for r in rows if not _parquet_exists(pq_dir, int(r[1]), int(r[2]))]
            _add(
                "INV-05",
                "Zero OPENING_LAP overtakes with corners on zero-telemetry races",
                len(bad_l1),
                f"{len(bad_l1)} OPENING_LAP overtake(s) carry corner attribution without telemetry.",
                bad_l1[:5],
            )
        else:
            _add("INV-05", "Zero OPENING_LAP overtakes with corners on zero-telemetry races", 0, "Table 'overtakes' absent.", skipped=True)

        # INV-06: Zero driver_profiles with sample_laps == 0 carrying fake non-null scores
        if _table_exists(con, "driver_profiles"):
            rows = con.execute(
                """
                SELECT season, driver_code, sample_laps, race_pace_z, consistency_score,
                       braking_score, high_speed_corner_score, low_speed_corner_score,
                       traction_exit_score, tyre_management_score, traffic_management_score
                FROM driver_profiles
                WHERE COALESCE(sample_laps, 0) = 0
                  AND (
                       race_pace_z IS NOT NULL
                    OR consistency_score IS NOT NULL
                    OR braking_score IS NOT NULL
                    OR high_speed_corner_score IS NOT NULL
                    OR low_speed_corner_score IS NOT NULL
                    OR traction_exit_score IS NOT NULL
                    OR tyre_management_score IS NOT NULL
                    OR traffic_management_score IS NOT NULL
                  )
                """
            ).fetchall()
            _add(
                "INV-06",
                "Zero zero-sample driver_profiles with fabricated non-null scores",
                len(rows),
                f"{len(rows)} driver_profiles row(s) have sample_laps == 0 with non-null pace/derived scores.",
                [list(r[:4]) for r in rows[:5]],
            )
        else:
            _add("INV-06", "Zero zero-sample driver_profiles with fabricated non-null scores", 0, "Table 'driver_profiles' absent.", skipped=True)

        # INV-08: Zero duplicate (season, round_number, session_code, driver_code, lap_number) in laps
        if _table_exists(con, "laps"):
            rows = con.execute(
                """
                SELECT season, round_number, session_code, driver_code, lap_number, COUNT(*) AS n
                FROM laps
                GROUP BY season, round_number, session_code, driver_code, lap_number
                HAVING COUNT(*) > 1
                """
            ).fetchall()
            _add(
                "INV-08",
                "Zero duplicate lap primary keys in laps",
                len(rows),
                f"{len(rows)} duplicate (season, round, session, driver, lap) key(s) in laps.",
                [list(r) for r in rows[:5]],
            )
        else:
            _add("INV-08", "Zero duplicate lap primary keys in laps", 0, "Table 'laps' absent.", skipped=True)
    finally:
        con.close()

    # INV-07: SQLite prospective_forecasts SHA-256 hash-chain validity
    if sqlite_path.is_file():
        scon = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
        scon.row_factory = sqlite3.Row
        try:
            tbl = scon.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='prospective_forecasts'"
            ).fetchone()
            if tbl is None:
                _add("INV-07", "SQLite prospective_forecasts SHA-256 hash-chain valid", 0, "Table absent.", skipped=True)
            else:
                f_rows = [
                    dict(r)
                    for r in scon.execute(
                        "SELECT * FROM prospective_forecasts WHERE record_hash IS NOT NULL ORDER BY rowid ASC"
                    ).fetchall()
                ]
                if not f_rows:
                    _add("INV-07", "SQLite prospective_forecasts SHA-256 hash-chain valid", 0, "No hashed rows present.")
                else:
                    ver = HashChainedLedger.verify_chain(f_rows)
                    ok = bool(ver.get("valid", False) or ver.get("chain_valid", False))
                    _add(
                        "INV-07",
                        "SQLite prospective_forecasts SHA-256 hash-chain valid",
                        0 if ok else 1,
                        f"Verified {len(f_rows)} chained forecast record(s): {ver}",
                        [] if ok else [ver],
                    )
        finally:
            scon.close()
    else:
        _add("INV-07", "SQLite prospective_forecasts SHA-256 hash-chain valid", 0, f"SQLite file not found: {sqlite_path}", skipped=True)

    # Sort INV-01..INV-08 cleanly
    checks.sort(key=lambda c: c["id"])
    failed_count = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "passed": failed_count == 0,
        "duckdb_path": str(duckdb_path),
        "sqlite_path": str(sqlite_path),
        "failed_count": failed_count,
        "checks": checks,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only APEX scientific & data-integrity invariant checker.")
    parser.add_argument("--duckdb", type=Path, default=settings.duckdb_path, help="Path to DuckDB analytical store.")
    parser.add_argument("--sqlite", type=Path, default=settings.sqlite_path, help="Path to SQLite operational store.")
    parser.add_argument("--parquet-dir", type=Path, default=settings.parquet_dir, help="Path to Parquet telemetry root.")
    parser.add_argument("--warn-only", action="store_true", help="Exit 0 even when invariants fail.")
    args = parser.parse_args(argv)

    report = check_invariants(args.duckdb, args.sqlite, args.parquet_dir)
    print(json.dumps(report, indent=2, default=str))
    if not report["passed"] and not args.warn_only:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
