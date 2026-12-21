"""Bounded historical queries for the development workstation."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path as PathParam, Query

from apex.api.deps import sanitize_nonfinite_json
from apex.config import ROOT_DIR, settings
from apex.db.workstation_archive import WorkstationArchive, permitted_race

router = APIRouter(prefix="/api/v1/workstation", tags=["workstation"])
Session = Annotated[str, Query(pattern=r"^(R|Q|S|SQ|FP[123])$")]
# The isolated snapshot preserves source bytes. Older acquisition assigned some
# pre-grid and post-finish packets to the nearest eligible lap.
LAP_METADATA = """
    SELECT driver_code, lap_number,
           CASE WHEN count(DISTINCT compound)=1 THEN min(compound) END AS compound,
           CASE WHEN count(DISTINCT tyre_life)=1 THEN min(tyre_life) END AS age,
           CASE WHEN count(DISTINCT lap_time_ms)=1 THEN min(lap_time_ms) END AS lapTime,
           CASE WHEN count(DISTINCT lap_start_time_s)=1 THEN min(lap_start_time_s) END AS lap_start
    FROM laps WHERE season = ? AND round_number = ? AND session_code = ?
    GROUP BY driver_code, lap_number
"""
ALIGNED_LAP_SAMPLE = """
    isfinite(session_time_s) AND isfinite(distance_m) AND session_time_s >= 0
    AND (meta.lap_start IS NULL OR NOT isfinite(meta.lap_start)
         OR (session_time_s >= meta.lap_start
             AND (meta.lapTime IS NULL OR NOT isfinite(meta.lapTime) OR meta.lapTime <= 0
                  OR session_time_s < meta.lap_start + meta.lapTime / 1000.0)))
"""
EVENT_TABLES = {
    "control": ("race_control", "category, flag, lap_number, event_time_s, message, source", "session_code = 'R'"),
    "passes": ("overtakes", "overtake_id, attacker, defender, lap_number, event_time_s, event_class, is_genuine_on_track, confidence, origin_corner, completion_corner, autopsy_json", "TRUE"),
    "encounters": ("competitive_encounters", "encounter_id, attacker, defender, lap_start, lap_end, start_time_s AS event_time_s, event_class, min_gap_s, origin_corner, conversion_corner, evidence_json", "TRUE"),
    "incidents": ("incidents", "incident_id, driver_code, lap_number, event_time_s, incident_type, severity, corner_number, evidence_text, source", "session_code = 'R'"),
}


def archive() -> WorkstationArchive:
    if settings.apex_workstation_dir:
        try:
            return WorkstationArchive(Path(settings.apex_workstation_dir))
        except (FileNotFoundError, ValueError):
            pass
    raise HTTPException(503, "Development archive is not available. Prepare a workstation snapshot first.")


def race_archive(season: int, round_number: int):
    if not permitted_race(season, round_number):
        raise HTTPException(404, "Race outside the development archive.")
    store = archive()
    race = store.races.get((season, round_number))
    if not race:
        raise HTTPException(404, "Race unavailable in the development archive.")
    return store, race


@router.get("/races")
def list_races():
    store = archive()
    return {"scope": "Development archive", "races": [
        {**{k: v for k, v in race.items() if k != "registration"},
         "has_geometry": bool(race.get("registration")),
         "telemetry_sessions": [session for session in dict.fromkeys(race.get("telemetry_sessions", []))
                                if store.partition(season, round_number, session)]}
        for (season, round_number), race in store.races.items()
    ]}


@router.get("/races/{season}/{round_number}")
def race_overview(season: int, round_number: int):
    store, race = race_archive(season, round_number)
    params = [season, round_number]
    results = store.query("""
        SELECT driver_code, driver_name, constructor_name, grid_position, position,
               laps_completed, status, time_text, source
        FROM session_results WHERE season = ? AND round_number = ? AND session_code = 'R'
        ORDER BY position NULLS LAST, driver_code
        """, params)
    laps = store.query("""
        SELECT driver_code, lap_number, position, stint, compound, tyre_life,
               lap_time_ms, track_status, is_pit_in_lap, is_pit_out_lap
        FROM laps WHERE season = ? AND round_number = ? AND session_code = 'R'
        ORDER BY driver_code, lap_number LIMIT 5000
        """, params)
    sessions = store.query("""
        SELECT session_code, session_name, status, source FROM sessions
        WHERE season = ? AND round_number = ? ORDER BY session_date_utc
        """, params)
    return sanitize_nonfinite_json({**race, "results": results, "laps": laps, "sessions": sessions})


@router.get("/races/{season}/{round_number}/events/{kind}")
def race_events(season: int, round_number: int, kind: str, offset: Annotated[int, Query(ge=0, le=10000)] = 0):
    store, _ = race_archive(season, round_number)
    if kind not in EVENT_TABLES:
        raise HTTPException(404, "Unknown event collection.")
    table, columns, eligibility = EVENT_TABLES[kind]
    rows = store.query(f"""
        SELECT {columns} FROM {table} WHERE season = ? AND round_number = ? AND {eligibility}
        ORDER BY event_time_s NULLS LAST, 1, 2 LIMIT 51 OFFSET ?
        """,
        [season, round_number, offset])
    return sanitize_nonfinite_json({"rows": rows[:50], "next_offset": offset + 50 if len(rows) > 50 else None})


@router.get("/races/{season}/{round_number}/qualifying")
def qualifying_archive(season: int, round_number: int):
    """Return source classifications. Qualifying telemetry is a separate product."""
    store, race = race_archive(season, round_number)
    rows = store.query("""
        SELECT driver_code, driver_name, constructor_name, position, q1_ms, q2_ms, q3_ms, source
        FROM session_results
        WHERE season = ? AND round_number = ? AND session_code = 'Q'
        ORDER BY position NULLS LAST, driver_code LIMIT 100
        """, [season, round_number])
    return sanitize_nonfinite_json({"rows": rows, "telemetry_available": "Q" in race["telemetry_sessions"]})


@router.get("/races/{season}/{round_number}/conditions")
def race_conditions(season: int, round_number: int):
    """Return bounded, provider-labelled race weather observations."""
    store, _ = race_archive(season, round_number)
    rows = store.query("""
        SELECT event_time_s, air_temp_c, track_temp_c, humidity_pct, rainfall, source
        FROM weather WHERE season = ? AND round_number = ? AND session_code = 'R'
            AND isfinite(event_time_s)
        ORDER BY event_time_s, source, air_temp_c, track_temp_c, humidity_pct, rainfall LIMIT 1501
        """, [season, round_number])
    return sanitize_nonfinite_json({"rows": rows[:1500], "complete": len(rows) <= 1500})


@router.get("/races/{season}/{round_number}/laps")
def lap_catalogue(season: int, round_number: int, session: Session = "R"):
    store, race = race_archive(season, round_number)
    path = store.partition(season, round_number, session)
    bounds = None
    if not path:
        return {"race": race["name"], "session": session, "laps": [], "bounds": bounds}
    identity = [str(path), season, round_number, session]
    rows = store.query(f"""
        WITH meta AS ({LAP_METADATA}), available AS (
            SELECT driver_code, lap_number, count(*) AS samples,
                   min(session_time_s) FILTER (WHERE isfinite(x) AND isfinite(y)
                       AND provenance_source IN ('pos','car_pos','interpolation')) AS first_position_time_s
            FROM read_parquet(?, hive_partitioning=false) t
            LEFT JOIN meta USING (driver_code, lap_number)
            WHERE t.season = ? AND t.round_number = ? AND t.session_code = ?
              AND driver_code IS NOT NULL AND lap_number > 0
              AND {ALIGNED_LAP_SAMPLE}
            GROUP BY driver_code, lap_number
            HAVING count(DISTINCT distance_m) >= 2 AND count(*) <= 3000
        )
        SELECT driver_code || '-' || lap_number AS id, driver_code AS driver, lap_number AS lap,
               compound, age, lapTime, samples, first_position_time_s
        FROM available LEFT JOIN meta USING (driver_code, lap_number)
        ORDER BY driver_code, lap_number LIMIT 3000
        """, [season, round_number, session, *identity])
    bounds = store.query("""
        SELECT greatest(0, min(session_time_s)) AS start_s, max(session_time_s) AS end_s,
               min(x) AS x_min, max(x) AS x_max, min(y) AS y_min, max(y) AS y_max
        FROM read_parquet(?, hive_partitioning=false)
        WHERE season = ? AND round_number = ? AND session_code = ?
          AND session_time_s >= 0 AND isfinite(session_time_s) AND isfinite(x) AND isfinite(y)
        """, identity)[0]
    return sanitize_nonfinite_json({"race": race["name"], "session": session, "laps": rows, "bounds": bounds})


@router.get("/races/{season}/{round_number}/telemetry")
def lap_telemetry(season: int, round_number: int,
                  laps: Annotated[list[str], Query(min_length=1, max_length=3)],
                  session: Session = "R"):
    store, race = race_archive(season, round_number)
    path = store.partition(season, round_number, session)
    if not path:
        raise HTTPException(404, "Telemetry unavailable for this session.")
    if len(set(laps)) != len(laps):
        raise HTTPException(422, "Select distinct laps.")
    selections = [re.fullmatch(r"([A-Z0-9]{2,5})-([1-9][0-9]{0,2})", lap) for lap in laps]
    if not all(selections):
        raise HTTPException(422, "Invalid driver and lap identifier.")
    traces = []
    for match in selections:
        assert match is not None
        driver, lap_text = match.groups()
        lap = int(lap_text)
        values = store.query(f"""
            WITH meta AS ({LAP_METADATA})
            SELECT session_time_s, distance_m, x, y, speed_kmh, throttle_pct, brake, provenance_source
            FROM read_parquet(?, hive_partitioning=false) t
            LEFT JOIN meta USING (driver_code, lap_number)
            WHERE t.season = ? AND t.round_number = ? AND t.session_code = ?
              AND driver_code = ? AND lap_number = ?
              AND {ALIGNED_LAP_SAMPLE}
            ORDER BY session_time_s, distance_m LIMIT 3001
            """, [season, round_number, session, str(path), season, round_number, session, driver, lap])
        if len({row["distance_m"] for row in values}) < 2:
            raise HTTPException(404, f"Insufficient samples for {driver}, lap {lap}.")
        if len(values) > 3000:
            raise HTTPException(422, f"Lap {lap} exceeds the safe sample limit.")
        meta = store.query("""
            SELECT CASE WHEN count(DISTINCT compound)=1 THEN min(compound) END AS compound,
                   CASE WHEN count(DISTINCT tyre_life)=1 THEN min(tyre_life) END AS age,
                   CASE WHEN count(DISTINCT lap_time_ms)=1 THEN min(lap_time_ms) END AS lapTime
            FROM laps WHERE season = ? AND round_number = ? AND session_code = ?
              AND driver_code = ? AND lap_number = ?
            """, [season, round_number, session, driver, lap])[0]
        traces.append({"id": f"{driver}-{lap}", "driver": driver, "lap": lap, **meta,
                       "rows": [list(row.values()) for row in values]})
    return sanitize_nonfinite_json({
        "race": race["name"], "season": season, "round": round_number, "session": session,
        "source": "APEX development snapshot · archived telemetry",
        "geometry": [], "corners": [], **(race["registration"] or {}), "traces": traces,
    })


@router.get("/races/{season}/{round_number}/replay")
def replay_samples(season: int, round_number: int,
                   start_s: Annotated[float, Query(ge=0, le=43200)],
                   duration_s: Annotated[int, Query(ge=1, le=90)] = 45, session: Session = "R"):
    store, _ = race_archive(season, round_number)
    path = store.partition(season, round_number, session)
    if not path:
        raise HTTPException(404, "Location telemetry unavailable for this session.")
    # One stored location nearest the end of each one-second bin, retaining actual timestamps.
    rows = store.query("""
        WITH positions AS (
            SELECT session_time_s AS t, driver_code AS driver,
                   CASE WHEN count(DISTINCT lap_number)=1 THEN min(lap_number) END AS lap,
                   min(x) AS x, min(y) AS y,
                   CASE WHEN count(DISTINCT speed_kmh)=1 THEN min(speed_kmh) END AS speed,
                   CASE WHEN count(DISTINCT provenance_source)=1 THEN min(provenance_source)
                        ELSE 'mixed archive sources' END AS source
            FROM read_parquet(?, hive_partitioning=false)
            WHERE season = ? AND round_number = ? AND session_code = ?
              AND session_time_s >= ? AND session_time_s < ?
              AND driver_code IS NOT NULL AND isfinite(x) AND isfinite(y)
              AND provenance_source IN ('pos', 'car_pos', 'interpolation')
            GROUP BY session_time_s, driver_code
            HAVING count(DISTINCT (x,y)) = 1
        )
        SELECT floor(t - ?) AS frame, t, driver, lap, x, y, speed, source
        FROM positions
        QUALIFY row_number() OVER (PARTITION BY frame, driver ORDER BY t DESC) = 1
        ORDER BY frame, driver LIMIT 3600
        """, [str(path), season, round_number, session, start_s, start_s + duration_s, start_s])
    frames = [[] for _ in range(duration_s)]
    for row in rows:
        frames[int(row.pop("frame"))].append(row)
    return sanitize_nonfinite_json({"start_s": start_s, "end_s": start_s + duration_s,
                                    "frame_seconds": 1, "frames": frames})


@router.get("/readiness")
def model_readiness():
    registry = settings.apex_registry_dir / "model_readiness.json"
    try:
        data = json.loads(registry.read_text())
        return {"independent_approval": data["independent_approval"], "models": data["targets"]}
    except (OSError, ValueError, KeyError):
        raise HTTPException(503, "Model readiness evidence is unavailable.")


@router.get("/coverage/evidence")
def coverage_evidence():
    """Read the audit report only when the linked manifest matches this snapshot."""
    store = archive()
    try:
        report = json.loads((ROOT_DIR / "docs/workstation/phase2-coverage.json").read_text(encoding="utf-8"))
        observed_manifest = hashlib.sha256((store.root / "manifest.json").read_bytes()).hexdigest()
        if report["schema_version"] != 1 or report["snapshot_manifest_sha256"] != observed_manifest:
            raise ValueError("Snapshot manifest changed")
        return report
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, "No audited coverage report matches this snapshot manifest.") from exc


@router.get("/prospective-readiness")
def prospective_readiness():
    """Report prospective validation dependencies. This endpoint does not open any ledger."""
    try:
        report = json.loads(
            (ROOT_DIR / "docs/workstation/phase2-prospective-readiness.json").read_text(encoding="utf-8")
        )
        if report["schema_version"] != 1 or report["historical_replay_scope"] != "RETROSPECTIVE_ONLY":
            raise ValueError("Unexpected prospective evidence schema")
        return report
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, "Prospective readiness evidence is unavailable.") from exc


@router.get("/races/{season}/{round_number}/corner-evidence")
def corner_evidence(season: int, round_number: int):
    store, _ = race_archive(season, round_number)
    totals = store.query("""
        SELECT 'pass_origin' AS layer, origin_corner AS corner, count(*) AS records,
               NULL::BIGINT AS resolved, NULL::BIGINT AS converted
        FROM overtakes WHERE season = ? AND round_number = ? AND is_genuine_on_track
        GROUP BY origin_corner
        UNION ALL
        SELECT 'pass_completion', completion_corner, count(*), NULL, NULL
        FROM overtakes WHERE season = ? AND round_number = ? AND is_genuine_on_track
        GROUP BY completion_corner
        UNION ALL
        SELECT 'incident', corner_number, count(*), NULL, NULL
        FROM incidents WHERE season = ? AND round_number = ? AND session_code = 'R'
        GROUP BY corner_number
        UNION ALL
        SELECT 'encounter_origin', origin_corner, count(*),
               count(*) FILTER (WHERE event_class IN ('CONVERTED_PASS','SUCCESSFUL_DEFENCE')),
               count(*) FILTER (WHERE event_class = 'CONVERTED_PASS')
        FROM competitive_encounters WHERE season = ? AND round_number = ?
        GROUP BY origin_corner
        ORDER BY layer, corner NULLS LAST
        """, [season, round_number] * 4)
    return {"rows": totals, "provenance": "Archived classifications with inferred corner assignments."}


@router.get("/races/{season}/{round_number}/corner-history")
def corner_history(season: int, round_number: int, corner: Annotated[int, Query(ge=1, le=99)]):
    store, race = race_archive(season, round_number)
    registration = race.get("registration") or {}
    layout = registration.get("layout")
    circuit = race.get("circuit_id")
    eligible = []
    for (year, round_), other in store.races.items():
        geometry = other.get("registration") or {}
        if (layout and circuit and other.get("circuit_id") == circuit
                and geometry.get("layout") == layout
                and geometry.get("geometrySource") == registration.get("geometrySource")
                and sum(point.get("number") == corner for point in geometry.get("corners", [])) == 1):
            eligible.append((year, round_))
    rows = []
    for year, round_ in sorted(eligible):
        counts = store.query("""
            SELECT count(*) AS detected,
                   count(*) FILTER (WHERE completion_corner IS NOT NULL) AS mapped,
                   count(*) FILTER (WHERE completion_corner = ?) AS at_turn
            FROM overtakes WHERE season = ? AND round_number = ? AND is_genuine_on_track
        """, [corner, year, round_])[0]
        rows.append({"season": year, "round_number": round_, **counts})
    return {"layout": layout, "corner": corner, "races": rows,
            "source": "Archived on-track detector records with inferred pass completion locations."}


@router.get("/research/encounters")
def encounter_research(
    season: Annotated[int | None, Query(ge=2022, le=2025)] = None,
    driver: Annotated[str | None, Query(pattern=r"^[A-Z0-9]{2,5}$")] = None,
):
    store = archive()
    rows = store.query("""
        SELECT r.season, r.round_number, r.race_name,
               count(*) AS total,
               count(*) FILTER (WHERE event_class = 'CONVERTED_PASS') AS converted,
               count(*) FILTER (WHERE event_class = 'SUCCESSFUL_DEFENCE') AS defended,
               count(*) FILTER (WHERE event_class = 'INTERRUPTED_PIT') AS interrupted,
               count(*) FILTER (WHERE event_class = 'RACE_END_OR_DNF') AS ended
        FROM competitive_encounters e
        JOIN races r USING (season,round_number)
        WHERE (? IS NULL OR r.season = ?)
          AND (? IS NULL OR e.attacker = ?)
          AND r.season BETWEEN 2022 AND 2025 AND r.round_number BETWEEN 1 AND 24
          AND (r.season < 2025 OR r.round_number <= 22)
        GROUP BY r.season, r.round_number, r.race_name
        ORDER BY r.season DESC, r.round_number
        """, [season, season, driver, driver])
    totals = {key: sum(row[key] for row in rows) for key in ("total","converted","defended","interrupted","ended")}
    return {"races": rows, "totals": totals,
            "provenance": "Stored encounter classifications, grouped by race. Driver filter applies to the attacker."}


@router.get("/research/origin-coverage")
def origin_coverage(season: Annotated[int, Query(ge=2022, le=2024)] = 2024):
    """Describe detector assignment missingness in pre-2025 development races."""
    store = archive()
    races = {round_number: race for (year, round_number), race in store.races.items() if year == season}
    rows = store.query("""
        SELECT round_number,
               count(*) AS encountered,
               count(*) FILTER (WHERE origin_corner IS NOT NULL) AS with_origin,
               count(*) FILTER (WHERE event_class IN ('CONVERTED_PASS','SUCCESSFUL_DEFENCE')) AS resolved,
               count(*) FILTER (WHERE event_class = 'CONVERTED_PASS') AS converted,
               count(*) FILTER (WHERE event_class = 'CONVERTED_PASS' AND origin_corner IS NOT NULL) AS converted_with_origin,
               count(*) FILTER (WHERE event_class = 'SUCCESSFUL_DEFENCE' AND origin_corner IS NOT NULL) AS defended_with_origin
        FROM competitive_encounters WHERE season = ? AND round_number IN (SELECT unnest(?::INTEGER[]))
        GROUP BY round_number ORDER BY round_number
        """, [season, list(races)])
    lookup = {row["round_number"]: row for row in rows}
    return {"season": season, "races": [
        {"round_number": round_number, "name": race["name"],
         "has_layout": bool(race.get("registration")), "counts": lookup.get(round_number)}
        for round_number, race in sorted(races.items())
    ]}


@router.get("/prediction-evidence")
def prediction_evidence():
    """Expose recorded development aggregate scores without opening any evaluation data."""
    path = settings.apex_registry_dir / "backend_release_candidate.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if not report["validation_scope"].startswith("Development 2025 R12-R22 only"):
            raise ValueError("Archive scope does not match the development report")
        results = report["model_validation"]
        selected = {}
        for target in ("next_lap_time", "overtake_3laps", "top10_finish"):
            summary = results[target]
            selected[target] = {key: summary[key] for key in (
                "test_rows", "test_races", "recommended_state", "baseline_comparisons", "calibration",
            )}
        return {
            "validation_scope": "Archived development evaluation, 2025 rounds 12–22",
            "generated_at_utc": report.get("generated_at_utc"),
            "model_validation": selected,
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Archived development evaluation is unavailable.")


@router.get("/races/{season}/{round_number}/tyre-encounters")
def tyre_encounters(season: int, round_number: int):
    store, _ = race_archive(season, round_number)
    rows = store.query("""
        SELECT encounter_id, attacker, defender, lap_start, event_class,
               attacker_compound, defender_compound, attacker_tyre_age, defender_tyre_age,
               CAST(FLOOR((ROW_NUMBER() OVER (ORDER BY start_time_s NULLS LAST,
                    encounter_id, attacker) - 1) / 50) AS INTEGER) * 50 AS event_page
        FROM competitive_encounters WHERE season = ? AND round_number = ?
        ORDER BY start_time_s NULLS LAST, encounter_id, attacker LIMIT 5001
        """, [season, round_number])
    if len(rows) > 5000:
        raise HTTPException(422, "Race exceeds the bounded encounter analysis capacity.")
    return {"rows": rows, "source": "Stored detector encounters and their recorded start-lap tyre context."}


@router.get("/research/archived-points/{season}")
def archived_points(season: Annotated[int, PathParam(ge=2022, le=2025)]):
    store = archive()
    rounds = [round_number for year, round_number in store.races if year == season]
    rows = store.query("""
        SELECT r.round_number, r.race_name, s.session_code, s.driver_code, s.driver_name,
               s.constructor_name, s.points
        FROM session_results s JOIN races r USING (season, round_number)
        WHERE r.season = ? AND r.round_number IN (SELECT unnest(?::INTEGER[]))
          AND s.session_code IN ('R','S') AND s.driver_code IS NOT NULL
        ORDER BY r.round_number, s.session_code, s.driver_code
        """, [season, rounds])
    return sanitize_nonfinite_json({"rows": rows, "season": season,
            "catalogued_rounds": len(rounds),
            "source": "Recorded race and sprint result points in the local development archive."})


@router.get("/scientific-evidence")
def scientific_evidence():
    """Expose selected V4.1 and V5 development aggregates without running a model."""
    path = settings.apex_registry_dir / "v4_1_v5_real_validation.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["data_scope"] != "DEVELOPMENT_PARTITION_ONLY (2022-01..2025-22)":
            raise ValueError("Unexpected evaluation scope")
        cliff = report["v4_1_real_data"]["m5_tyre_cliff_conformal"]
        physics = report["v5_real_data"]["programme_a_vehicle_physics"]
        attribution = report["v5_real_data"]["programme_c_driver_constructor_separation"]
        inverse = physics["inverse_dynamics"]
        identifiability = attribution["identifiability"]
        return sanitize_nonfinite_json({
            "generated_at_utc": report["generated_at_utc"],
            "scope": "Archived development research, 2022 through 2025 round 22",
            "tyre_cliff": {
                "decision": cliff["promotion_decision"],
                "calibration_laps": cliff["calibration"]["calibration_scores_n"],
                "target_coverage": cliff["calibration"]["target_coverage"],
                "benchmark": {key: cliff["benchmark"][key] for key in (
                    "eval_laps", "kalman_state_space_mae_s", "persistence_baseline_mae_s",
                    "expanding_ols_linear_mae_s", "kalman_pi90_empirical_coverage",
                )},
            },
            "vehicle_physics": {
                "sample_lap": physics["sample_lap"],
                "sample_count": physics["n_samples"],
                "fit_count": inverse["n_samples"],
                "metrics": {metric: {field: inverse[metric][field] for field in (
                    "value", "ci95", "units", "confounding_note",
                )} for metric in ("specific_power_W_per_kg", "drag_proxy_inv_m")},
                "rmse": inverse["model_rmse_mps2"],
                "baseline_rmse": inverse["constant_accel_baseline_rmse_mps2"],
            },
            "driver_constructor": {
                "panel_size": attribution["panel_driver_races"],
                "train_size": attribution["train_driver_races_2022_2024"],
                "connected_components": identifiability["connected_components"],
                "prior_sensitivity_s": attribution["prior_sensitivity_max_shift_s"],
                "benchmark": {key: attribution["out_of_sample_2025_benchmark"][key] for key in (
                    "test_n", "hierarchical_separation_rmse_s", "raw_driver_mean_baseline_rmse_s",
                    "car_season_only_baseline_rmse_s",
                )},
                "independent_decision": report["independent_validation_framework"][
                    "driver_constructor_separation"
                ]["recommended_state"],
            },
        })
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Archived development research is unavailable.")
