from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from apex.acquisition.codex_bridge import decode_codex_payload, snapshot_sqlite_readonly
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.live.providers import OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor
from apex.models.features import (
    audit_zero_leakage,
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
    is_codex_audit_race,
)
from apex.models.overtake_model import partition_codex_audit, train_overtake_tournament
from apex.processing.map_matching import GeospatialMapMatcher
from apex.processing.reliability import ReliabilityIntelligenceEngine
from apex.simulation.strategy_engine import StrategySimulator
from apex.v2_interfaces import (
    DynamicBayesianUpdater,
    HMMCircuitMapMatcher,
    HashChainedLedger,
    HierarchicalDriverCircuitPrior,
    RegulationDriftMonitor,
    v2_registry,
)


def test_hmm_map_matcher_continuity():
    angles = np.linspace(0, 2 * np.pi, 100, endpoint=False)
    geom = [{"d": float(i * 50.0), "x": float(1000 * np.cos(a)), "y": float(1000 * np.sin(a))} for i, a in enumerate(angles)]
    corners = [
        {"number": 1, "name": "T1", "distance_m": 500.0, "x": float(1000 * np.cos(0.628)), "y": float(1000 * np.sin(0.628))},
        {"number": 2, "name": "T2", "distance_m": 2500.0, "x": -1000.0, "y": 0.0},
    ]
    circ = {"circuit_id": "test_ring", "length_m": 5000.0, "geometry": geom, "corners": corners, "registration_uncertainty_m": 10.0}
    matcher = GeospatialMapMatcher(circ)
    xs = [1000 * np.cos(a) for a in angles[:15]]
    ys = [1000 * np.sin(a) for a in angles[:15]]
    res = matcher.match_trajectory_hmm(xs, ys)
    assert len(res) == 15
    dists = [r["distance_m"] for r in res]
    # Forward continuity strictly respected around track loop
    assert dists[-1] > dists[0]
    assert v2_registry.get("map_matcher") is HMMCircuitMapMatcher


def test_hash_chained_forecast_ledger_and_tamper_detection(tmp_path):
    sql = SQLiteStore(tmp_path / "ops.db")
    for lap in (10, 11, 12):
        sql.record_prospective_forecast(
            {
                "forecast_id": f"F-TEST-L{lap}",
                "mode": "EMULATOR",
                "model_id": "ovt-hgb-v1",
                "season": 2024,
                "round_number": 12,
                "session_code": "R",
                "prediction_ts": f"2024-07-07T14:{lap}:00Z",
                "lap_number": lap,
                "horizon": "3_laps",
                "subject_key": "VER>NOR",
                "predicted_prob": 0.42 + lap * 0.01,
                "ci_low": 0.25,
                "ci_high": 0.65,
            }
        )
    ok = sql.verify_forecast_hash_chain()
    assert ok["valid"] is True
    assert ok["verified_count"] == 3

    # Verify tamper detection
    with sql.connection() as conn:
        conn.execute("UPDATE prospective_forecasts SET predicted_prob = 0.99 WHERE forecast_id = 'F-TEST-L11'")
    broken = sql.verify_forecast_hash_chain()
    assert broken["valid"] is False
    assert broken["broken_at"] == "F-TEST-L11"


def test_v2_bayesian_and_hierarchical_priors():
    hier = HierarchicalDriverCircuitPrior(prior_mean=0.25, prior_strength=10.0)
    post = hier.shrink(group_mean=0.75, n_obs=10)
    assert abs(post["posterior_mean"] - 0.5) < 1e-4

    bayes = DynamicBayesianUpdater(prior_strength=8.0)
    u = bayes.update_probability(prior_prob=0.3, observed_events=2, observed_trials=2)
    assert u["posterior_prob"] > 0.3
    assert 0.0 <= u["ci_low"] < u["posterior_prob"] < u["ci_high"] <= 1.0


def test_codex_bridge_decode_and_ro_snapshot(tmp_path):
    payload = '@1["2023-03-05T14:01:02.639000+00:00",7953,100,295,11200,0,7,1,1141,12]'
    d = decode_codex_payload("car_data", payload)
    assert d["speed"] == 295 and d["driver_number"] == 1 and d["drs"] == 12

    src = tmp_path / "source.sqlite"
    con = sqlite3.connect(str(src))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (k INTEGER PRIMARY KEY, v TEXT)")
    con.execute("INSERT INTO t VALUES (1, 'alpha'), (2, 'beta')")
    con.commit()
    con.close()

    dst = tmp_path / "snap.sqlite"
    scon = snapshot_sqlite_readonly(src, dst)
    assert scon.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 2
    scon.close()


def test_codex_audit_quarantine_and_zero_leakage():
    assert is_codex_audit_race(2026, 1) is True
    assert is_codex_audit_race(2025, 24) is True
    assert is_codex_audit_race(2024, 12) is False

    # Synthetic multi-race check including a quarantined 2026 race
    rows = []
    res_rows = []
    for s, r in [(2023, 1), (2024, 1), (2026, 1)]:
        for drv, p0, base in [("VER", 2, 88000.0), ("LEC", 1, 88200.0)]:
            res_rows.append({"season": s, "round_number": r, "session_code": "R", "driver_code": drv, "driver_number": 1 if drv == "VER" else 16, "driver_name": drv, "constructor_id": "rb" if drv == "VER" else "fer", "constructor_name": "Team", "grid_position": p0, "position": 1 if drv == "VER" else 2, "status": "Finished", "points": 25.0, "laps_completed": 25, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": None, "source": "t"})
            for ln in range(1, 26):
                pos = 1 if (drv == "VER" and ln > 10) or (drv == "LEC" and ln <= 10) else 2
                rows.append({"season": s, "round_number": r, "session_code": "R", "driver_code": drv, "driver_number": 1, "constructor_id": "t", "lap_number": ln, "position": pos, "lap_time_ms": base + ln * 30.0, "sector1_ms": 30000.0, "sector2_ms": 30000.0, "sector3_ms": 28000.0, "compound": "MEDIUM", "tyre_life": ln, "stint": 1, "is_pit_out_lap": False, "is_pit_in_lap": False, "pit_duration_ms": None, "track_status": "1", "is_accurate": True, "speed_i1": 300.0, "speed_i2": 300.0, "speed_fl": 295.0, "speed_st": 310.0, "lap_start_time_s": ln * 90.0, "gap_to_leader_s": 0.0 if pos == 1 else 0.7, "interval_s": 0.0 if pos == 1 else 0.7, "source": "t"})
    ldf = pd.DataFrame(rows)
    rdf = pd.DataFrame(res_rows)

    audit = audit_zero_leakage(ldf, rdf, cutoff_lap=12)
    assert audit["passed"] is True
    assert audit["details"]["laptime_unconditional_invariance"]["row_match"] is True
    assert audit["details"]["outcome_horizon_invariance"]["row_match"] is True

    ovt = build_overtake_dataset(ldf, rdf)
    dev, ext = partition_codex_audit(ovt)
    assert not ext.empty
    assert (ext["season"] == 2026).all()
    assert not (dev["season"] == 2026).any()

    # Check Nine-Check audit + unconditional vs conditional lap mode
    assert audit.get("checks_passed") == 9
    uncond = build_laptime_dataset(ldf, mode="unconditional")
    assert not uncond.empty


def test_drift_monitor_missing_telemetry_hmm_and_live_resilience(tmp_path):
    # PSI Drift check
    rng = np.random.default_rng(7)
    d = RegulationDriftMonitor.audit_feature_drift(
        {"interval_s": rng.normal(1.2, 0.4, 200)},
        {"interval_s": rng.normal(2.2, 0.4, 200)},
    )
    assert d["max_psi"] > 0.25 and d["status"] == "SIGNIFICANT_ERA_SHIFT"

    # Heading-aware HMM preserves NaN gaps honestly
    angles = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    geom = [{"d": float(i * 80.0), "x": float(800 * np.cos(a)), "y": float(800 * np.sin(a))} for i, a in enumerate(angles)]
    hmm = HMMCircuitMapMatcher({"length_m": 4800.0, "geometry": geom, "corners": [{"number": 1, "distance_m": 400.0}]})
    res = hmm.match_trajectory([800.0, np.nan, 750.0], [0.0, np.nan, 250.0])
    assert res[1]["phase"] == "MISSING_TELEMETRY" and res[1]["distance_m"] is None

    # Live provider 8-channel health + auth expiry resilience + 16-col StreamProcessor radar
    prov = OpenF1LiveProvider(session_key=9999)
    prov._session_meta = {"session_key": 9999, "season": 2026, "round_number": 1}
    h = prov.health()
    assert h["is_live_provider_verified"] is False
    assert len(h["supported_channels"]) == 8

    sql = SQLiteStore(tmp_path / "live_ops.db")
    sp = LiveStreamProcessor(prov, sql)
    snap = sp.process_events([
        {"channel": "lap", "event_ts": "2026-03-01T14:05:00Z", "payload": {"driver_code": "RUS", "driver_number": 63, "lap_number": 5, "position": 1, "lap_time_ms": 82100.0, "interval_s": 0.0}},
        {"channel": "lap", "event_ts": "2026-03-01T14:05:01Z", "payload": {"driver_code": "LEC", "driver_number": 16, "lap_number": 5, "position": 2, "lap_time_ms": 81500.0, "interval_s": 0.65}},
    ])
    assert "intelligence_radar" in snap
    assert snap["intelligence_radar"]["active_close_battles"] == 1


def test_crn_pareto_adaptive_tree_and_pu_replacement(tmp_path):
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    duck.upsert_df("races", pd.DataFrame([{"season": 2024, "round_number": 1, "race_name": "Bahrain", "official_name": "Bahrain", "circuit_id": "bahrain", "circuit_name": "Bahrain", "country": "BH", "locality": "Sakhir", "race_date": "2024-03-02", "status": "COMPLETED", "total_laps": 40, "format": "conventional", "source": "t"}]))
    laps = []
    res = []
    for pos, drv, con in [(1, "VER", "red_bull"), (2, "PER", "red_bull")]:
        res.append({"season": 2024, "round_number": 1, "session_code": "R", "driver_code": drv, "driver_number": pos, "driver_name": drv, "constructor_id": con, "constructor_name": "Red Bull", "grid_position": pos, "position": pos, "status": "Finished", "points": 25.0, "laps_completed": 40, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": 1, "source": "t"})
        for ln in range(1, 41):
            laps.append({"season": 2024, "round_number": 1, "session_code": "R", "driver_code": drv, "driver_number": pos, "constructor_id": con, "lap_number": ln, "position": pos, "lap_time_ms": 93000.0 + ln * 35.0, "sector1_ms": 30000.0, "sector2_ms": 32000.0, "sector3_ms": 31000.0, "compound": "MEDIUM" if ln < 20 else "HARD", "tyre_life": ln if ln < 20 else ln - 19, "stint": 1 if ln < 20 else 2, "is_pit_out_lap": ln == 20, "is_pit_in_lap": ln == 19, "pit_duration_ms": 22000.0 if ln == 19 else None, "track_status": "1", "is_accurate": True, "speed_i1": 300.0, "speed_i2": 300.0, "speed_fl": 290.0, "speed_st": 315.0, "lap_start_time_s": ln * 93.0, "gap_to_leader_s": 0.0 if pos == 1 else 2.5, "interval_s": 0.0 if pos == 1 else 2.5, "source": "t"})
    duck.upsert_df("session_results", pd.DataFrame(res))
    duck.upsert_df("laps", pd.DataFrame(laps))

    sim = StrategySimulator(duck)
    par = sim.optimize_pareto_strategies(2024, 1, "VER", from_lap=10, candidate_compounds=["HARD", "MEDIUM"], n_monte_carlo=30)
    assert par["supported"] is True and par["method"] == "CRN_AR1_CVaR90_Regret"
    assert "cvar90_s" in par["all_candidates"][0] and "expected_regret_s" in par["all_candidates"][0]

    tree = sim.simulate_adaptive_decision_tree(2024, 1, "VER", nominal_pit_lap=20, from_lap=10)
    assert tree["supported"] is True and tree["expected_saving_vs_rigid_s"] > 0

    rel = ReliabilityIntelligenceEngine(duck)
    pu = rel.optimize_component_replacement("red_bull", current_unit_races=7, remaining_races=6)
    assert pu["recommendation"] in ("REPLACE_NOW", "HOLD_EXISTING_ALLOCATION")

