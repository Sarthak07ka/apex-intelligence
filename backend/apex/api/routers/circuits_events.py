from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Path, Query

from apex.api.deps import get_duck, get_sqlite
from apex.processing.circuits import CircuitIntelligenceEngine
from apex.processing.corner_study import build_corner_study
from apex.processing.incidents import IncidentIntelligenceEngine
from apex.processing.overtakes import OvertakeIntelligenceEngine

router = APIRouter(prefix="/api/v1", tags=["circuits-events"])


@router.get("/circuits")
def list_circuits(with_geometry_only: bool = False) -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    circuit_versions = sqlite.list_circuits()
    circuits = {}
    for layout in sorted(circuit_versions, key=lambda c: (
        bool(c["geometry"] or c["corners"]), c["season_to"], c["layout_version"]
    ), reverse=True):
        circuits.setdefault(layout["circuit_id"], layout)
    cm_counts = {
        r["circuit_id"]: r
        for r in duck.query(
            """
            SELECT circuit_id,
                   SUM(passages_count) AS passages,
                   SUM(encounters_count) AS encounters,
                   SUM(genuine_overtakes_count) AS overtakes,
                   SUM(incidents_count) AS incidents
            FROM corner_metrics
            GROUP BY circuit_id
            """
        )
    }
    out = []
    for c in sorted(circuits.values(), key=lambda c: c["circuit_name"].casefold()):
        has_geom = len(c.get("geometry", [])) > 0 or len(c.get("corners", [])) > 0
        if with_geometry_only and not has_geom:
            continue
        stats = cm_counts.get(c["circuit_id"], {})
        out.append(
            {
                "circuit_id": c["circuit_id"],
                "circuit_name": c["circuit_name"],
                "country": c["country"],
                "locality": c["locality"],
                "layout_version": c["layout_version"],
                "length_m": c["length_m"],
                "corner_count": len(c.get("corners", [])),
                "has_geometry": has_geom,
                "overtaking_assistance_type": c["overtaking_assistance_type"],
                "source": c["source"],
                "stats": stats,
            }
        )
    return {"count": len(out), "circuits": out}


@router.get("/circuits/{circuit_id}")
def get_circuit_intelligence(circuit_id: str) -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    eng = CircuitIntelligenceEngine(sqlite, duck)
    net = eng.get_opportunity_network(circuit_id)
    if not net["circuit"]:
        raise HTTPException(status_code=404, detail="Circuit not found")
    fp = eng.get_circuit_fingerprint(circuit_id)
    races = duck.query(
        "SELECT season, round_number, race_name, race_date, status FROM races WHERE circuit_id=? ORDER BY season DESC",
        [circuit_id],
    )
    reference = None
    if circuit_id == "silverstone":
        layout = next((
            c for c in sqlite.list_circuits()
            if c["circuit_id"] == circuit_id and c["layout_version"] == "2022.v1"
        ), None)
        if layout is not None:
            reference = {
                "length_m": layout["length_m"],
                "corners": [{"number": c["number"], "distance_m": c.get("distance_m")} for c in layout["corners"]],
            }
    return {
        **net,
        "counterfactual_reference": reference,
        "fingerprint": fp,
        "historical_races": races,
    }


@router.get("/circuits/{circuit_id}/overtake-study")
def get_circuit_overtake_study(
    circuit_id: str,
    season: Optional[int] = Query(None, ge=1950, le=2100),
) -> dict:
    circuit = get_sqlite().get_circuit(circuit_id)
    if not circuit:
        raise HTTPException(status_code=404, detail="Circuit not found")
    return build_corner_study(get_duck(), circuit, season)


@router.get("/circuits/{circuit_id}/corners/{corner_number}")
def get_corner_investigation(
    circuit_id: str,
    corner_number: int = Path(..., ge=1, le=50),
) -> dict:
    sqlite = get_sqlite()
    duck = get_duck()
    circ = sqlite.get_circuit(circuit_id)
    if not circ:
        raise HTTPException(status_code=404, detail="Circuit not found")
    corner_meta = next((c for c in circ.get("corners", []) if int(c["number"]) == corner_number), None)
    history = duck.query(
        """
        SELECT cm.*, r.race_name
        FROM corner_metrics cm
        LEFT JOIN races r ON cm.season = r.season AND cm.round_number = r.round_number
        WHERE cm.circuit_id = ? AND cm.corner_number = ?
        ORDER BY cm.season DESC, cm.round_number DESC
        """,
        [circuit_id, corner_number],
    )
    overtakes_here = duck.query(
        """
        SELECT overtake_id, season, round_number, lap_number, attacker, defender,
               origin_corner, completion_corner, speed_delta_kmh, tyre_age_delta, confidence
        FROM overtakes
        WHERE circuit_id = ? AND is_genuine_on_track = TRUE
          AND (completion_corner = ? OR origin_corner = ?)
        ORDER BY season DESC, round_number DESC
        LIMIT 30
        """,
        [circuit_id, corner_number, corner_number],
    )
    incidents_here = duck.query(
        """
        SELECT incident_id, season, round_number, lap_number, driver_code,
               incident_type, severity, weather_condition, evidence_text
        FROM incidents
        WHERE circuit_id = ? AND corner_number = ?
        ORDER BY season DESC, round_number DESC
        LIMIT 25
        """,
        [circuit_id, corner_number],
    )
    return {
        "circuit_id": circuit_id,
        "circuit_name": circ["circuit_name"],
        "corner_number": corner_number,
        "corner_meta": corner_meta,
        "seasonal_metrics": history,
        "overtakes": overtakes_here,
        "incidents": incidents_here,
    }


@router.get("/overtakes")
def list_overtakes(
    season: Optional[int] = Query(None, ge=1950, le=2100),
    round_number: Optional[int] = Query(None, ge=1, le=30),
    circuit_id: Optional[str] = None,
    driver: Optional[str] = None,
    genuine_only: bool = True,
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    duck = get_duck()
    where = ["1=1"]
    params = []
    if season is not None:
        where.append("o.season = ?")
        params.append(season)
    if round_number is not None:
        where.append("o.round_number = ?")
        params.append(round_number)
    if circuit_id:
        where.append("o.circuit_id = ?")
        params.append(circuit_id)
    if driver:
        where.append("(o.attacker = ? OR o.defender = ?)")
        params.extend([driver.upper(), driver.upper()])
    if genuine_only:
        where.append("o.is_genuine_on_track = TRUE")
    sql_w = " AND ".join(where)
    rows = duck.query(
        f"""
        SELECT o.*, r.race_name
        FROM overtakes o
        LEFT JOIN races r ON o.season = r.season AND o.round_number = r.round_number
        WHERE {sql_w}
        ORDER BY o.season DESC, o.round_number DESC, o.lap_number ASC
        LIMIT ?
        """,
        [*params, limit],
    )
    return {"count": len(rows), "overtakes": rows}


@router.get("/overtakes/{overtake_id}/autopsy")
def get_overtake_autopsy(overtake_id: str) -> dict:
    eng = OvertakeIntelligenceEngine(get_sqlite(), get_duck())
    res = eng.get_autopsy(overtake_id)
    if not res["found"]:
        raise HTTPException(status_code=404, detail="Overtake not found")
    return res


@router.get("/encounters")
def list_encounters(
    season: Optional[int] = Query(None, ge=1950, le=2100),
    round_number: Optional[int] = Query(None, ge=1, le=30),
    circuit_id: Optional[str] = None,
    driver: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    duck = get_duck()
    where = ["1=1"]
    params = []
    if season is not None:
        where.append("e.season = ?")
        params.append(season)
    if round_number is not None:
        where.append("e.round_number = ?")
        params.append(round_number)
    if circuit_id:
        where.append("e.circuit_id = ?")
        params.append(circuit_id)
    if driver:
        where.append("(e.attacker = ? OR e.defender = ?)")
        params.extend([driver.upper(), driver.upper()])
    sql_w = " AND ".join(where)
    rows = duck.query(
        f"""
        SELECT e.*, r.race_name
        FROM competitive_encounters e
        LEFT JOIN races r ON e.season = r.season AND e.round_number = r.round_number
        WHERE {sql_w}
        ORDER BY e.season DESC, e.round_number DESC, e.lap_start ASC
        LIMIT ?
        """,
        [*params, limit],
    )
    return {"count": len(rows), "encounters": rows}


@router.get("/incidents")
def list_incidents(
    season: Optional[int] = Query(None, ge=1950, le=2100),
    circuit_id: Optional[str] = None,
    driver: Optional[str] = None,
    incident_type: Optional[str] = None,
    limit: int = Query(120, ge=1, le=500),
) -> dict:
    duck = get_duck()
    eng = IncidentIntelligenceEngine(get_sqlite(), duck)
    where = ["1=1"]
    params = []
    if season is not None:
        where.append("i.season = ?")
        params.append(season)
    if circuit_id:
        where.append("i.circuit_id = ?")
        params.append(circuit_id)
    if driver:
        where.append("i.driver_code = ?")
        params.append(driver.upper())
    if incident_type:
        where.append("i.incident_type = ?")
        params.append(incident_type)
    sql_w = " AND ".join(where)
    rows = duck.query(
        f"""
        SELECT i.*, r.race_name
        FROM incidents i
        LEFT JOIN races r ON i.season = r.season AND i.round_number = r.round_number
        WHERE {sql_w}
        ORDER BY i.season DESC, i.round_number DESC, i.lap_number ASC
        LIMIT ?
        """,
        [*params, limit],
    )
    exposure = eng.get_exposure_summary(circuit_id)
    return {"count": len(rows), "incidents": rows, "exposure_summary": exposure}
