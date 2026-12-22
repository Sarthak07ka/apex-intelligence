from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.simulation.strategy_engine import StrategySimulator


def _race_row(
    *,
    season: int = 2024,
    round_number: int = 1,
    total_laps: int = 20,
    status: str = "COMPLETED",
    race_name: str = "Test GP",
) -> Dict[str, Any]:
    return {
        "season": season,
        "round_number": round_number,
        "race_name": race_name,
        "official_name": race_name,
        "circuit_id": "bahrain",
        "circuit_name": "Bahrain",
        "country": "BH",
        "locality": "Sakhir",
        "race_date": "2024-03-02",
        "status": status,
        "total_laps": total_laps,
        "format": "conventional",
        "source": "test",
    }


def _result_row(season: int, round_number: int, driver: str, pos: int, total_laps: int) -> Dict[str, Any]:
    return {
        "season": season,
        "round_number": round_number,
        "session_code": "R",
        "driver_code": driver,
        "driver_number": pos,
        "driver_name": driver,
        "constructor_id": f"team_{pos}",
        "constructor_name": f"Team {pos}",
        "grid_position": pos,
        "position": pos,
        "status": "Finished",
        "points": float(26 - pos),
        "laps_completed": total_laps,
        "time_text": None,
        "q1_ms": None,
        "q2_ms": None,
        "q3_ms": None,
        "fastest_lap_rank": 1,
        "source": "test",
    }


def _lap_rows(
    season: int,
    round_number: int,
    driver: str,
    pos: int,
    total_laps: int,
    *,
    compound: str = "MEDIUM",
) -> List[Dict[str, Any]]:
    rows = []
    pit_in = max(2, total_laps // 2 - 1)
    pit_out = pit_in + 1
    for ln in range(1, total_laps + 1):
        rows.append(
            {
                "season": season,
                "round_number": round_number,
                "session_code": "R",
                "driver_code": driver,
                "driver_number": pos,
                "constructor_id": f"team_{pos}",
                "lap_number": ln,
                "position": pos,
                "lap_time_ms": 93000.0 + ln * 35.0,
                "sector1_ms": 30000.0,
                "sector2_ms": 32000.0,
                "sector3_ms": 31000.0,
                "compound": compound if ln < pit_out else "HARD",
                "tyre_life": ln if ln < pit_out else ln - pit_in,
                "stint": 1 if ln < pit_out else 2,
                "is_pit_out_lap": ln == pit_out,
                "is_pit_in_lap": ln == pit_in,
                "pit_duration_ms": 22000.0 if ln == pit_in else None,
                "track_status": "1",
                "is_accurate": True,
                "speed_i1": 300.0,
                "speed_i2": 300.0,
                "speed_fl": 290.0,
                "speed_st": 315.0,
                "lap_start_time_s": ln * 93.0,
                "gap_to_leader_s": 0.0 if pos == 1 else 2.5,
                "interval_s": 0.0 if pos == 1 else 2.5,
                "source": "test",
            }
        )
    return rows


def _seed_store(
    tmp_path: Path,
    *,
    total_laps: int = 20,
    races: Optional[List[Dict[str, Any]]] = None,
    results: Optional[List[Dict[str, Any]]] = None,
    laps: Optional[List[Dict[str, Any]]] = None,
    name: str = "sim",
) -> DuckStore:
    duck = DuckStore(tmp_path / f"{name}.duckdb", tmp_path / f"{name}_pq")
    if races is None:
        races = [_race_row(total_laps=total_laps)]
    if results is None:
        results = [
            _result_row(2024, 1, driver, pos, total_laps)
            for pos, driver in enumerate(("VER", "PER", "LEC"), start=1)
        ]
    if laps is None:
        laps = []
        for pos, driver in enumerate(("VER", "PER", "LEC"), start=1):
            laps.extend(_lap_rows(2024, 1, driver, pos, total_laps))
    duck.upsert_df("races", pd.DataFrame(races))
    if results:
        duck.upsert_df("session_results", pd.DataFrame(results))
    if laps:
        duck.upsert_df("laps", pd.DataFrame(laps))
    return duck


def test_short_race_fails_closed_instead_of_returning_empty_frontier(tmp_path: Path) -> None:
    duck = _seed_store(tmp_path, total_laps=6)
    sim = StrategySimulator(duck)

    single = sim.simulate_race_strategy(2024, 1, "VER", [], n_monte_carlo=10)
    assert single["supported"] is True
    assert len(single["lap_trace"]) == 6

    pareto = sim.optimize_pareto_strategies(2024, 1, "VER", n_monte_carlo=10)
    assert pareto["supported"] is False
    assert "remaining laps" in pareto["reason"]
    assert "pareto_frontier" not in pareto

    tree = sim.simulate_adaptive_decision_tree(2024, 1, "VER", nominal_pit_lap=3, from_lap=1)
    assert tree["supported"] is True
    assert tree["opportunistic_sc_branch"]["trigger_lap"] < tree["nominal_green_branch"]["pit_lap"]

    # A pit lap outside the race must not be silently dropped and reported as a stop.
    invalid_tree = sim.simulate_adaptive_decision_tree(2024, 1, "VER", nominal_pit_lap=6, from_lap=1)
    assert invalid_tree["supported"] is False
    assert "outside" in invalid_tree["reason"]

    # No earlier lap exists for the opportunistic branch when the nominal stop is immediate.
    no_early_lap = sim.simulate_adaptive_decision_tree(2024, 1, "VER", nominal_pit_lap=2, from_lap=1)
    assert no_early_lap["supported"] is False


def test_degenerate_inputs_are_rejected_cleanly(tmp_path: Path) -> None:
    sim = StrategySimulator(_seed_store(tmp_path, total_laps=20))

    assert sim.simulate_race_strategy(2024, 1, "VER", [], n_monte_carlo=0)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], n_monte_carlo=-4)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], sc_probability_per_lap=1.2)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], sc_probability_per_lap=-0.1)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], deg_multiplier=0.0)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], deg_multiplier=-1.0)["supported"] is False
    assert sim.simulate_race_strategy(2024, 1, "VER", [], pit_loss_s=float("nan"))["supported"] is False

    bad_comp = sim.simulate_race_strategy(2024, 1, "VER", [{"pit_lap": 10, "next_compound": "BANANA"}])
    assert bad_comp["supported"] is False and "Unknown next_compound" in bad_comp["reason"]
    late_pit = sim.simulate_race_strategy(2024, 1, "VER", [{"pit_lap": 25, "next_compound": "HARD"}])
    assert late_pit["supported"] is False and "outside" in late_pit["reason"]
    past_pit = sim.simulate_race_strategy(
        2024, 1, "VER", [{"pit_lap": 5, "next_compound": "HARD"}], from_lap=10
    )
    assert past_pit["supported"] is False and "before" in past_pit["reason"]
    dup_pit = sim.simulate_race_strategy(
        2024,
        1,
        "VER",
        [{"pit_lap": 10, "next_compound": "HARD"}, {"pit_lap": 10, "next_compound": "SOFT"}],
    )
    assert dup_pit["supported"] is False and "Duplicate" in dup_pit["reason"]

    assert sim.optimize_pareto_strategies(2024, 1, "VER", n_monte_carlo=0)["supported"] is False
    assert sim.optimize_pareto_strategies(2024, 1, "VER", from_lap=50)["supported"] is False
    assert sim.optimize_pareto_strategies(
        2024, 1, "VER", candidate_compounds=["BANANA"]
    )["supported"] is False

    assert sim.simulate_adaptive_decision_tree(2024, 1, "VER", nominal_pit_lap=50)["supported"] is False
    assert sim.simulate_adaptive_decision_tree(
        2024, 1, "VER", nominal_pit_lap=5, from_lap=10
    )["supported"] is False
    assert sim.simulate_adaptive_decision_tree(
        2024, 1, "VER", nominal_pit_lap=15, from_lap=5, sc_opportunity_prob=1.5
    )["supported"] is False
    assert sim.forecast_championship(2024, n_monte_carlo=0)["supported"] is False
    assert sim.forecast_championship(2024, n_monte_carlo=-10)["supported"] is False

    # Valid calls remain supported and reproducible.
    valid_a = sim.simulate_race_strategy(
        2024, 1, "VER", [{"pit_lap": 10, "next_compound": "HARD"}], n_monte_carlo=12, seed=9
    )
    valid_b = sim.simulate_race_strategy(
        2024, 1, "VER", [{"pit_lap": 10, "next_compound": "HARD"}], n_monte_carlo=12, seed=9
    )
    assert valid_a["supported"] is True
    assert valid_a["expected_total_time_s"] == valid_b["expected_total_time_s"]


def test_missing_lap_state_is_causal_and_retired_or_unknown_driver_unsupported(tmp_path: Path) -> None:
    base_laps: List[Dict[str, Any]] = []
    for pos, driver in enumerate(("VER", "PER", "LEC"), start=1):
        base_laps.extend(_lap_rows(2024, 1, driver, pos, 20))

    # Missing lap 10 for VER must not fall back to future lap 20 state.
    missing_10 = [r for r in base_laps if not (r["driver_code"] == "VER" and r["lap_number"] == 10)]

    future_soft = []
    future_hard = []
    for r in missing_10:
        if r["driver_code"] == "VER" and r["lap_number"] > 10:
            soft = dict(r, compound="SOFT", tyre_life=r["lap_number"] - 9)
            hard = dict(r, compound="HARD", tyre_life=r["lap_number"] - 2)
            future_soft.append(soft)
            future_hard.append(hard)
        else:
            future_soft.append(dict(r))
            future_hard.append(dict(r))

    sim_a = StrategySimulator(_seed_store(tmp_path, laps=future_soft, name="future_soft"))
    sim_b = StrategySimulator(_seed_store(tmp_path, laps=future_hard, name="future_hard"))
    res_a = sim_a.simulate_race_strategy(2024, 1, "VER", [], from_lap=10, n_monte_carlo=15, seed=5)
    res_b = sim_b.simulate_race_strategy(2024, 1, "VER", [], from_lap=10, n_monte_carlo=15, seed=5)
    assert res_a["supported"] is True and res_b["supported"] is True
    # Future-only compound/tyre-life changes must not alter the counterfactual from lap 10.
    assert res_a["expected_total_time_s"] == res_b["expected_total_time_s"]

    retired_laps = [
        r for r in base_laps if not (r["driver_code"] == "VER" and r["lap_number"] > 5)
    ]
    retired_sim = StrategySimulator(_seed_store(tmp_path, laps=retired_laps, name="retired"))
    retired = retired_sim.simulate_race_strategy(2024, 1, "VER", [], from_lap=10, n_monte_carlo=10)
    assert retired["supported"] is False
    assert "no lap data at or after" in retired["reason"]

    missing_driver = sim_a.simulate_race_strategy(2024, 1, "HAM", [], from_lap=1, n_monte_carlo=10)
    assert missing_driver["supported"] is False
    assert "not found" in missing_driver["reason"]


def test_cancelled_rounds_and_deterministic_championship_confidence(tmp_path: Path) -> None:
    races_with_future = [
        _race_row(round_number=1, race_name="Round 1"),
        _race_row(round_number=2, status="CANCELLED", race_name="Cancelled GP"),
        _race_row(round_number=3, status="SCHEDULED", race_name="Future GP"),
    ]
    results = [
        _result_row(2024, 1, driver, pos, 20)
        for pos, driver in enumerate(("VER", "PER", "LEC"), start=1)
    ]
    laps: List[Dict[str, Any]] = []
    for pos, driver in enumerate(("VER", "PER", "LEC"), start=1):
        laps.extend(_lap_rows(2024, 1, driver, pos, 20))

    sim_future = StrategySimulator(
        _seed_store(tmp_path, races=races_with_future, results=results, laps=laps, name="cancel_future")
    )
    forecast = sim_future.forecast_championship(2024, n_monte_carlo=30)
    assert forecast["supported"] is True
    assert forecast["remaining_rounds"] == 1  # cancelled round 2 is not a future points race
    assert forecast["coverage"] == "PARTIALLY_SUPPORTED"
    assert forecast["envelope"]["confidence"] is None
    assert forecast["envelope"]["confidence_is_calibrated"] is False

    # Season completed once the only remaining round is cancelled: deterministic outcome.
    races_done = [
        _race_row(round_number=1, race_name="Round 1"),
        _race_row(round_number=2, status="CANCELLED", race_name="Cancelled GP"),
    ]
    sim_done = StrategySimulator(
        _seed_store(tmp_path, races=races_done, results=results, laps=laps, name="cancel_done")
    )
    done = sim_done.forecast_championship(2024, n_monte_carlo=30, seed=42)
    assert done["supported"] is True
    assert done["remaining_rounds"] == 0
    assert done["coverage"] == "FULLY_SUPPORTED"
    assert done["provenance"] == "SIMULATION"
    assert done["envelope"]["confidence"] == 1.0
    assert done["envelope"]["confidence_is_calibrated"] is False
    probs = {row["driver_code"]: row["title_probability"] for row in done["driver_title_probs"]}
    assert probs == {"VER": 1.0, "PER": 0.0, "LEC": 0.0}
    assert sum(c["title_probability"] for c in done["constructor_title_probs"]) == 1.0

    # Only a cancelled race and no observed results still abstains.
    sim_cancel_only = StrategySimulator(
        _seed_store(
            tmp_path,
            races=[_race_row(round_number=1, status="CANCELLED", race_name="Cancelled GP")],
            results=[],
            laps=[],
            name="cancel_only",
        )
    )
    abstained = sim_cancel_only.forecast_championship(2024, n_monte_carlo=30)
    assert abstained["supported"] is False
    assert abstained["abstained"] is True
