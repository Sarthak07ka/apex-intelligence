from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

from apex.api.deps import get_duck
from apex.processing.drivers_constructors import DriverConstructorIntelligence
from apex.processing.reliability import ReliabilityIntelligenceEngine
from apex.processing.tyres import TyreIntelligenceEngine
from apex.simulation.pit_wall import VirtualPitWallEngine
from apex.simulation.strategy_engine import StrategySimulator

router = APIRouter(prefix="/api/v1", tags=["intelligence-simulation"])


class PitStopInput(BaseModel):
    pit_lap: int = Field(ge=1, le=100)
    next_compound: str = Field(pattern="^(SOFT|MEDIUM|HARD|INTERMEDIATE|WET)$")


class SimulationRequest(BaseModel):
    season: int = Field(ge=2022, le=2030)
    round_number: int = Field(ge=1, le=30)
    driver_code: str = Field(min_length=2, max_length=5)
    pit_stops: List[PitStopInput] = Field(default_factory=list)
    from_lap: int = Field(default=1, ge=1, le=100)
    pit_loss_s: Optional[float] = Field(default=None, ge=10.0, le=45.0, allow_inf_nan=False)
    sc_probability_per_lap: float = Field(default=0.018, ge=0.0, le=0.25, allow_inf_nan=False)
    traffic_penalty_s: float = Field(default=0.45, ge=0.0, le=3.0, allow_inf_nan=False)
    deg_multiplier: float = Field(default=1.0, ge=0.3, le=3.0, allow_inf_nan=False)
    n_monte_carlo: int = Field(default=200, ge=20, le=1000)


@router.get("/drivers")
def list_driver_profiles(
    season: Optional[int] = Query(None, ge=1950, le=2100),
    driver: Optional[str] = None,
) -> dict:
    duck = get_duck()
    where = ["1=1"]
    params = []
    if season is not None:
        where.append("season = ?")
        params.append(season)
    if driver:
        where.append("driver_code = ?")
        params.append(driver.upper())
    rows = duck.query(
        f"""
        SELECT * FROM driver_profiles
        WHERE {' AND '.join(where)}
        ORDER BY season DESC, race_pace_z DESC
        """,
        params,
    )
    return {"count": len(rows), "drivers": rows}


@router.get("/drivers/{driver_code}/history")
def get_driver_history(driver_code: str) -> dict:
    duck = get_duck()
    d = driver_code.upper()
    profiles = duck.query(
        "SELECT * FROM driver_profiles WHERE driver_code=? ORDER BY season ASC", [d]
    )
    races = duck.query(
        """
        SELECT sr.season, sr.round_number, r.race_name, sr.constructor_id,
               sr.grid_position, sr.position, sr.points, sr.status
        FROM session_results sr
        JOIN races r ON sr.season = r.season AND sr.round_number = r.round_number
        WHERE sr.driver_code = ? AND sr.session_code = 'R'
        ORDER BY sr.season DESC, sr.round_number DESC
        LIMIT 40
        """,
        [d],
    )
    return {"driver_code": d, "seasonal_profiles": profiles, "recent_races": races}


@router.get("/constructors")
def list_constructors(season: Optional[int] = Query(None, ge=1950, le=2100)) -> dict:
    eng = DriverConstructorIntelligence(get_duck())
    return {"constructors": eng.get_constructor_weaknesses(season)}


@router.get("/tyres/race/{season}/{round_number}")
def get_race_tyre_stints(
    season: int = Path(..., ge=1950, le=2100),
    round_number: int = Path(..., ge=1, le=30),
) -> dict:
    eng = TyreIntelligenceEngine(get_duck())
    return {"season": season, "round_number": round_number, "stints": eng.analyze_race_stints(season, round_number)}


@router.get("/tyres/benchmarks")
def get_tyre_benchmarks(circuit_id: Optional[str] = None) -> dict:
    eng = TyreIntelligenceEngine(get_duck())
    return {"circuit_id": circuit_id, "benchmarks": eng.get_compound_benchmarks(circuit_id)}


@router.get("/tyres/forecast")
def forecast_tyre_stint(
    compound: str = Query("MEDIUM"),
    current_tyre_age: int = Query(10, ge=0, le=70),
    base_lap_ms: float = Query(90000.0, ge=50000.0, le=180000.0, allow_inf_nan=False),
    horizon_laps: int = Query(15, ge=1, le=50),
    circuit_id: Optional[str] = None,
) -> dict:
    eng = TyreIntelligenceEngine(get_duck())
    return eng.forecast_stint(compound, current_tyre_age, base_lap_ms, horizon_laps, circuit_id)


@router.post("/strategy/simulate")
def simulate_strategy(req: SimulationRequest) -> dict:
    sim = StrategySimulator(get_duck())
    return sim.simulate_race_strategy(
        season=req.season,
        round_number=req.round_number,
        driver_code=req.driver_code,
        pit_stops=[s.model_dump() for s in req.pit_stops],
        from_lap=req.from_lap,
        pit_loss_s=req.pit_loss_s,
        sc_probability_per_lap=req.sc_probability_per_lap,
        traffic_penalty_s=req.traffic_penalty_s,
        deg_multiplier=req.deg_multiplier,
        n_monte_carlo=req.n_monte_carlo,
    )


@router.get("/pitwall/briefing")
def get_pit_wall_briefing(
    season: int = Query(..., ge=1950, le=2100),
    round_number: int = Query(..., ge=1, le=30),
    lap_number: int = Query(20, ge=1, le=90),
    driver_code: str = Query("VER"),
) -> dict:
    eng = VirtualPitWallEngine(get_duck())
    return eng.get_pit_wall_briefing(season, round_number, lap_number, driver_code)


@router.get("/strategy/pareto")
def get_pareto_strategies(
    season: int = Query(..., ge=1950, le=2100),
    round_number: int = Query(..., ge=1, le=30),
    driver_code: str = Query("VER"),
    from_lap: int = Query(1, ge=1, le=90),
) -> dict:
    sim = StrategySimulator(get_duck())
    return sim.optimize_pareto_strategies(season, round_number, driver_code, from_lap=from_lap)


@router.get("/constructors/reliability")
def get_constructor_reliability(season: Optional[int] = Query(None, ge=1950, le=2100)) -> dict:
    eng = ReliabilityIntelligenceEngine(get_duck())
    return {
        "season": season,
        "constructors": eng.get_constructor_reliability(season),
        "lap_survival_curve": eng.get_lap_survival_curve(season),
    }


@router.get("/constructors/reliability/optimize")
def optimize_pu_replacement(
    constructor_id: str = Query("red_bull"),
    current_unit_races: int = Query(5, ge=1, le=24),
    remaining_races: int = Query(5, ge=1, le=24),
    expected_base_points_per_race: float = Query(12.0, ge=0.0, le=26.0, allow_inf_nan=False),
    grid_penalty_spots: int = Query(10, ge=5, le=20),
    season: int = Query(2026, ge=2022, le=2030),
    component_type: str = Query("ICE"),
) -> dict:
    eng = ReliabilityIntelligenceEngine(get_duck())
    return eng.optimize_component_replacement(
        constructor_id=constructor_id,
        current_unit_races=current_unit_races,
        remaining_races=remaining_races,
        expected_base_points_per_race=expected_base_points_per_race,
        grid_penalty_spots=grid_penalty_spots,
        season=season,
        component_type=component_type,
    )


@router.get("/championship/forecast")
def forecast_championship(
    season: int = Query(2026, ge=2022, le=2030),
    n_monte_carlo: int = Query(400, ge=50, le=2000),
) -> dict:
    sim = StrategySimulator(get_duck())
    return sim.forecast_championship(season=season, n_monte_carlo=n_monte_carlo)


@router.get("/strategy/adaptive-tree")
def get_adaptive_decision_tree(
    season: int = Query(..., ge=1950, le=2100),
    round_number: int = Query(..., ge=1, le=30),
    driver_code: str = Query("VER"),
    nominal_pit_lap: int = Query(24, ge=2, le=85),
    nominal_compound: str = Query("HARD"),
    from_lap: int = Query(1, ge=1, le=85),
    sc_opportunity_prob: float = Query(0.22, ge=0.0, le=1.0, allow_inf_nan=False),
) -> dict:
    sim = StrategySimulator(get_duck())
    return sim.simulate_adaptive_decision_tree(
        season=season,
        round_number=round_number,
        driver_code=driver_code,
        nominal_pit_lap=nominal_pit_lap,
        nominal_compound=nominal_compound,
        from_lap=from_lap,
        sc_opportunity_prob=sc_opportunity_prob,
    )
