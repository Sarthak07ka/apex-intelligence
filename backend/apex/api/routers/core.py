from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from apex.api.deps import get_duck, get_sqlite, sanitize_nonfinite_json
from apex.processing.reconstruction import RaceReconstructionEngine
from apex.processing.telemetry import TelemetryEngine

router = APIRouter(prefix="/api/v1", tags=["core"])


@router.get("/health")
def health() -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    races_cnt = duck.query("SELECT COUNT(*) AS n FROM races")[0]["n"]
    return {
        "status": "ok",
        "service": "APEX Intelligence API",
        "version": "0.1.0",
        "races_indexed": races_cnt,
        "models_registered": len(sqlite.list_models()),
    }


@router.get("/overview")
def command_centre_overview(season: Optional[int] = None) -> dict:
    sqlite = get_sqlite()
    duck = get_duck()

    where_s = "WHERE season = ?" if season is not None else ""
    params = [season] if season is not None else []

    race_counts = duck.query(
        f"""
        SELECT COUNT(*) AS total_races,
               SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_races,
               MIN(season) AS min_season,
               MAX(season) AS max_season
        FROM races {where_s}
        """,
        params,
    )[0]

    processed_races = duck.query(
        f"""
        SELECT r.season, r.round_number, r.race_name, r.circuit_id, r.race_date,
               COUNT(DISTINCT l.driver_code) AS drivers,
               COUNT(l.lap_number) AS lap_rows
        FROM races r
        JOIN laps l ON r.season = l.season AND r.round_number = l.round_number AND l.session_code='R'
        {"WHERE r.season = ?" if season is not None else ""}
        GROUP BY r.season, r.round_number, r.race_name, r.circuit_id, r.race_date
        ORDER BY r.season DESC, r.round_number DESC
        """,
        params,
    )
    for pr in processed_races:
        pr["has_telemetry"] = duck.telemetry_path(pr["season"], pr["round_number"], "R").exists()

    overtake_stats = duck.query(
        f"""
        SELECT COUNT(*) AS total_events,
               SUM(CASE WHEN is_genuine_on_track THEN 1 ELSE 0 END) AS genuine_overtakes
        FROM overtakes {where_s}
        """,
        params,
    )[0]
    enc_count = duck.query(f"SELECT COUNT(*) AS n FROM competitive_encounters {where_s}", params)[0]["n"]
    inc_count = duck.query(f"SELECT COUNT(*) AS n FROM incidents {where_s}", params)[0]["n"]
    laps_count = duck.query(f"SELECT COUNT(*) AS n FROM laps {where_s}", params)[0]["n"]

    models = sqlite.list_models()
    findings = sqlite.list_research_findings()
    workers = sqlite.list_workers()

    return {
        "historical_scope": race_counts,
        "analytical_counts": {
            "laps_stored": laps_count,
            "telemetry_races": sum(1 for r in processed_races if r["has_telemetry"]),
            "lap_supported_races": len(processed_races),
            "competitive_encounters": enc_count,
            "genuine_overtakes": overtake_stats["genuine_overtakes"] or 0,
            "total_position_exchanges": overtake_stats["total_events"] or 0,
            "incidents_classified": inc_count,
            "circuits_registered": len(sqlite.list_circuits()),
        },
        "recent_processed_races": processed_races[:12],
        # Both forecast execution paths fail closed while independent
        # approval and a verified issuer are unavailable.
        "operational_models": [],
        "total_models": len(models),
        "featured_research": findings[:4],
        "workers": workers,
    }


@router.get("/races")
def list_races(season: Optional[int] = None, telemetry_only: bool = False) -> dict:
    duck = get_duck()
    where = "WHERE r.season = ?" if season is not None else ""
    params = [season] if season is not None else []
    rows = duck.query(
        f"""
        SELECT r.*,
               (SELECT COUNT(*) FROM laps l WHERE l.season=r.season AND l.round_number=r.round_number AND l.session_code='R') AS lap_rows,
               (SELECT COUNT(*) FROM overtakes o WHERE o.season=r.season AND o.round_number=r.round_number AND o.is_genuine_on_track=TRUE) AS genuine_overtakes,
               (SELECT COUNT(*) FROM competitive_encounters e WHERE e.season=r.season AND e.round_number=r.round_number) AS encounters,
               (SELECT COUNT(*) FROM incidents i WHERE i.season=r.season AND i.round_number=r.round_number) AS incidents,
               (SELECT sr.driver_code FROM session_results sr WHERE sr.season=r.season AND sr.round_number=r.round_number AND sr.session_code='R' AND sr.position=1 LIMIT 1) AS winner
        FROM races r
        {where}
        ORDER BY r.season DESC, r.round_number ASC
        """,
        params,
    )
    out = []
    for r in rows:
        has_tel = duck.telemetry_path(r["season"], r["round_number"], "R").exists()
        r["has_telemetry"] = has_tel
        r["readiness_tier"] = (
            "FULLY_SUPPORTED" if has_tel else ("PARTIALLY_SUPPORTED" if (r["lap_rows"] or 0) > 0 else "METADATA_ONLY")
        )
        if telemetry_only and not has_tel:
            continue
        out.append(r)
    return {"count": len(out), "races": out}


@router.get("/races/{season}/{round_number}")
def get_race_detail(season: int, round_number: int) -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    recon = RaceReconstructionEngine(sqlite, duck)
    timeline = recon.get_race_timeline_summary(season, round_number)
    if not timeline["race"]:
        raise HTTPException(status_code=404, detail="Race not found")
    race_meta = timeline["race"]
    if int(race_meta.get("season", -1)) != season or int(race_meta.get("round_number", -1)) != round_number:
        raise HTTPException(status_code=409, detail="Race artifact identity mismatch")
    results_r = duck.query(
        "SELECT * FROM session_results WHERE season=? AND round_number=? AND session_code='R' ORDER BY position NULLS LAST",
        [season, round_number],
    )
    results_q = duck.query(
        "SELECT * FROM session_results WHERE season=? AND round_number=? AND session_code='Q' ORDER BY position NULLS LAST",
        [season, round_number],
    )
    return sanitize_nonfinite_json(
        {
            **timeline,
            "race_results": results_r,
            "qualifying_results": results_q,
        }
    )


@router.get("/races/{season}/{round_number}/laps")
def get_race_laps(
    season: int,
    round_number: int,
    driver: Optional[str] = None,
) -> dict:
    duck = get_duck()
    where = "AND driver_code = ?" if driver else ""
    params = [season, round_number, *([driver.upper()] if driver else [])]
    rows = duck.query(
        f"""
        SELECT driver_code, constructor_id, lap_number, position, lap_time_ms,
               sector1_ms, sector2_ms, sector3_ms, compound, tyre_life, stint,
               is_pit_in_lap, is_pit_out_lap, pit_duration_ms, track_status,
               gap_to_leader_s, interval_s
        FROM laps
        WHERE season=? AND round_number=? AND session_code='R' {where}
        ORDER BY lap_number ASC, position ASC
        """,
        params,
    )
    return {"count": len(rows), "laps": rows}


@router.get("/races/{season}/{round_number}/snapshot")
def get_race_snapshot(season: int, round_number: int, t_s: float = Query(600.0, ge=0.0)) -> dict:
    recon = RaceReconstructionEngine(get_sqlite(), get_duck())
    snap = recon.get_snapshot_at_time(season, round_number, t_s)
    if snap.get("supported") and (int(snap.get("season", season)) != season or int(snap.get("round_number", round_number)) != round_number):
        raise HTTPException(status_code=409, detail="Snapshot race identity mismatch")
    return sanitize_nonfinite_json(snap)


@router.get("/races/{season}/{round_number}/replay")
def get_race_replay(
    season: int,
    round_number: int,
    start_s: float = Query(0.0, ge=0.0),
    end_s: float = Query(300.0, ge=1.0),
    step_s: float = Query(1.0, ge=0.25, le=5.0),
) -> dict:
    recon = RaceReconstructionEngine(get_sqlite(), get_duck())
    rep = recon.get_replay_keyframes(season, round_number, start_s, end_s, step_s)
    if rep.get("supported") and (int(rep.get("season", season)) != season or int(rep.get("round_number", round_number)) != round_number):
        raise HTTPException(status_code=409, detail="Replay race identity mismatch")
    return sanitize_nonfinite_json(rep)


@router.get("/races/{season}/{round_number}/telemetry/compare")
def compare_telemetry(
    season: int,
    round_number: int,
    drivers: List[str] = Query(..., description="Up to 4 driver codes"),
    lap_number: Optional[int] = None,
    session_code: str = "R",
) -> dict:
    eng = TelemetryEngine(get_sqlite(), get_duck())
    return sanitize_nonfinite_json(eng.compare_lap_telemetry(season, round_number, drivers, lap_number, session_code))
