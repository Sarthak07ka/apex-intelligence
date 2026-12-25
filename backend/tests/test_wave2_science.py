from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.backtester import _calibrated_probability_band
from apex.models.features import (
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
)
from apex.models.leakage_audit_v3 import HoldoutAuditDB, audit_no_leakage
from apex.models.overtake_model import race_block_brier_ci
from apex.processing.circuits import CircuitIntelligenceEngine
from apex.processing.corner_study import build_corner_study
from apex.processing.drivers_constructors import DriverConstructorIntelligence
from apex.processing.encounters import CompetitiveEncounterEngine
from apex.processing.incidents import IncidentIntelligenceEngine
from apex.processing.key_moments import KeyMomentsEngine
from apex.processing.origin_detector import (
    ObservationBasedOriginDetector,
    SegmentTraceObservation,
)
from apex.processing.overtakes import OvertakeIntelligenceEngine
from apex.processing.tyres import TyreIntelligenceEngine
from apex.research.statistical_studies import ResearchPublicationEngine
from apex.simulation.strategy_engine import StrategySimulator
from scripts.data_invariants import check_invariants


def _base_lap(**overrides):
    row = {
        "season": 2024,
        "round_number": 1,
        "session_code": "R",
        "driver_code": "VER",
        "driver_number": 1,
        "constructor_id": "rbr",
        "lap_number": 1,
        "position": 1,
        "lap_time_ms": 90000.0,
        "sector1_ms": 30000.0,
        "sector2_ms": 30000.0,
        "sector3_ms": 30000.0,
        "compound": "MEDIUM",
        "tyre_life": 1,
        "stint": 1,
        "is_pit_out_lap": False,
        "is_pit_in_lap": False,
        "pit_duration_ms": None,
        "track_status": "1",
        "is_accurate": True,
        "speed_i1": 300.0,
        "speed_i2": 300.0,
        "speed_fl": 290.0,
        "speed_st": 310.0,
        "lap_start_time_s": 0.0,
        "gap_to_leader_s": 0.0,
        "interval_s": 0.0,
        "source": "test",
    }
    row.update(overrides)
    return row


def test_b13_incidents_chequered_vsc_sc_dsq_dns_dedup(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    duck.upsert_df(
        "laps",
        pd.DataFrame([_base_lap(lap_number=55, lap_start_time_s=4900.0)]),
    )
    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {
                    "season": 2024, "round_number": 1, "session_code": "R",
                    "driver_code": "HAM", "driver_number": 44, "driver_name": "Hamilton",
                    "constructor_id": "mer", "constructor_name": "Mercedes",
                    "grid_position": 5, "position": 20, "status": "Disqualified (Illegal skid block wear)",
                    "points": 0.0, "laps_completed": 55, "source": "test",
                },
                {
                    "season": 2024, "round_number": 1, "session_code": "R",
                    "driver_code": "STR", "driver_number": 18, "driver_name": "Stroll",
                    "constructor_id": "ast", "constructor_name": "Aston",
                    "grid_position": 10, "position": None, "status": "Withdrew (Did not start)",
                    "points": 0.0, "laps_completed": 0, "source": "test",
                },
            ]
        ),
    )
    duck.upsert_df(
        "race_control",
        pd.DataFrame(
            [
                {"season": 2024, "round_number": 1, "session_code": "R", "event_time_s": 5000.0, "lap_number": 55, "category": "Flag", "flag": "CHEQUERED", "message": "CHEQUERED FLAG"},
                {"season": 2024, "round_number": 1, "session_code": "R", "event_time_s": 1000.0, "lap_number": 12, "category": "SafetyCar", "flag": None, "message": "VIRTUAL SAFETY CAR DEPLOYED"},
                {"season": 2024, "round_number": 1, "session_code": "R", "event_time_s": 1005.0, "lap_number": 12, "category": "SafetyCar", "flag": None, "message": "VIRTUAL SAFETY CAR DEPLOYED"},
                {"season": 2024, "round_number": 1, "session_code": "R", "event_time_s": 2000.0, "lap_number": 22, "category": "SafetyCar", "flag": None, "message": "ALL CARS MAY OVERTAKE THE SAFETY CAR"},
                {"season": 2024, "round_number": 1, "session_code": "R", "event_time_s": 2050.0, "lap_number": 22, "category": "SafetyCar", "flag": None, "message": "SAFETY CAR IN THIS LAP"},
            ]
        ),
    )
    IncidentIntelligenceEngine(sqlite, duck).process_race(2024, 1, "bahrain")
    rows = duck.query("SELECT * FROM incidents")
    types = [r["incident_type"] for r in rows]
    assert "RED_FLAG_INCIDENT" not in types
    assert "SAFETY_CAR_TRIGGER" not in types
    assert types.count("VSC_TRIGGER") == 1
    assert "DISQUALIFICATION" in types
    assert "WITHDRAWAL" in types
    assert "MECHANICAL_RETIREMENT" not in types


def test_b14_b28_b25_encounters_and_overtakes_integrity(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    laps = []
    # Lap 1: HAM P1, VER P2 (started P4) -> OPENING_LAP must have NULL corners w/o telemetry
    # Lap 2: HAM P1, VER P2 (yellow flag '2' on defender) -> YELLOW_FLAG_EXCHANGE
    # Lap 3: VER P1, HAM P2 (yellow flag passed under '2' on defender's ln-1)
    # Lap 4: HAM P1, VER P2 (pit cycle? no, green!) -> clean pass L5->L6
    # Lap 5: HAM P1, VER P2 (gap 0.7s, missing tyre_life -> None, not 0)
    # Lap 6: VER P1, HAM P2 (genuine on-track pass linked to real encounter!)
    # Lap 7: VER P1, NOR P2 (gap 0.5s, ends at race end -> RACE_END_OR_DNF, converted=False, defended=False)
    for ln, entries in [
        (1, [("HAM", 1, "1", 0.0, 1), ("VER", 2, "1", 0.8, 1), ("NOR", 3, "1", 1.5, 1)]),
        (2, [("HAM", 1, "2", 0.0, 2), ("VER", 2, "1", 0.6, 2), ("NOR", 3, "1", 2.0, 2)]),
        (3, [("VER", 1, "1", 0.0, 3), ("HAM", 2, "1", 0.5, 3), ("NOR", 3, "1", 3.0, 3)]),
        (4, [("HAM", 1, "1", 0.0, 4), ("VER", 2, "1", 1.0, 4), ("NOR", 3, "1", 3.5, 4)]),
        (5, [("HAM", 1, "1", 0.0, None), ("VER", 2, "1", 0.7, None), ("NOR", 3, "1", 4.0, 5)]),
        (6, [("VER", 1, "1", 0.0, 6), ("HAM", 2, "1", 0.6, 6), ("NOR", 3, "1", 4.5, 6)]),
        (7, [("VER", 1, "1", 0.0, 7), ("NOR", 2, "1", 0.5, 7), ("HAM", 3, "1", 5.0, 7)]),
    ]:
        for drv, pos, ts, intv, tl in entries:
            laps.append(_base_lap(lap_number=ln, driver_code=drv, position=pos, track_status=ts, interval_s=intv, tyre_life=tl, lap_start_time_s=ln * 90.0))
    duck.upsert_df("laps", pd.DataFrame(laps))
    duck.upsert_df(
        "session_results",
        pd.DataFrame([
            {"season": 2024, "round_number": 1, "session_code": "R", "driver_code": "VER", "driver_number": 1, "driver_name": "Ver", "constructor_id": "rbr", "constructor_name": "RBR", "grid_position": 4, "position": 1, "status": "Finished", "points": 25.0, "laps_completed": 7, "source": "test"},
            {"season": 2024, "round_number": 1, "session_code": "R", "driver_code": "HAM", "driver_number": 44, "driver_name": "Ham", "constructor_id": "mer", "constructor_name": "MER", "grid_position": 1, "position": 2, "status": "Finished", "points": 18.0, "laps_completed": 7, "source": "test"},
            {"season": 2024, "round_number": 1, "session_code": "R", "driver_code": "NOR", "driver_number": 4, "driver_name": "Nor", "constructor_id": "mcl", "constructor_name": "MCL", "grid_position": 3, "position": 3, "status": "Finished", "points": 15.0, "laps_completed": 7, "source": "test"},
        ]),
    )
    CompetitiveEncounterEngine(sqlite, duck).process_race(2024, 1, "spa")
    OvertakeIntelligenceEngine(sqlite, duck).process_race(2024, 1, "spa")

    encs = duck.query("SELECT * FROM competitive_encounters")
    end_enc = [e for e in encs if e["event_class"] == "RACE_END_OR_DNF"]
    assert len(end_enc) >= 1
    assert all(e["converted"] is False and e["defended"] is False for e in end_enc)

    ovts = {o["overtake_id"]: o for o in duck.query("SELECT * FROM overtakes")}
    l1 = ovts["OVT-2024-01-L01-VER-GRID"]
    assert l1["origin_corner"] is None and l1["completion_corner"] is None
    assert l1["drs_or_assist"] is None

    l3 = ovts["OVT-2024-01-L03-VER-HAM"]
    assert l3["is_genuine_on_track"] is False
    assert l3["event_class"] == "YELLOW_FLAG_EXCHANGE"

    # Zero dangling encounter_ids across all overtakes
    real_eids = {e["encounter_id"] for e in encs}
    for o in ovts.values():
        assert o["encounter_id"] is None or o["encounter_id"] in real_eids

    l6 = ovts["OVT-2024-01-L06-VER-HAM"]
    assert l6["is_genuine_on_track"] is True
    assert l6["drs_or_assist"] is None  # no DRS telemetry
    aut = json.loads(l6["autopsy_json"])
    assert aut["closing_rate_unit"] == "s_per_lap"


def test_b32_origin_detector_no_clamps() -> None:
    det = ObservationBasedOriginDetector()
    # Downstream segment loses 1.2s (should NOT be clamped to -0.5)
    segs = [
        SegmentTraceObservation("T1", True, 250.0, 250.0, 140.0, 130.0, 1.0, 0.85, 0.5, 1.0),
        SegmentTraceObservation("STRAIGHT", False, 290.0, 285.0, 300.0, 298.0, 0.85, 2.05, 0.6, 1.0),
    ]
    res = det.detect_origin(segs)
    t1_ev = res.evidence_chain[0]
    assert t1_ev["downstream_gain_s"] == pytest.approx(-1.2, abs=1e-3)

    # Pass directly on final segment after upstream corner origin -> corner_lag may be 0 (not forced to 1)
    segs2 = [
        SegmentTraceObservation("T1", True, 250.0, 250.0, 140.0, 130.0, 1.0, 0.7, 0.8, 1.0),
        SegmentTraceObservation("STRAIGHT_PASS", False, 290.0, 280.0, 305.0, 295.0, 0.7, 0.0, 1.5, 1.0),
    ]
    res2 = det.detect_origin(segs2)
    assert res2.attribution_class == "UPSTREAM_CORNER_ORIGIN"
    assert res2.corner_lag == 0


def test_b27_circuits_no_zero_entry_and_physically_consistent(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "an.duckdb", tmp_path / "pq")
    sqlite.upsert_circuit(
        {
            "circuit_id": "ring",
            "layout_version": "v1",
            "season_from": 2022,
            "season_to": 2026,
            "circuit_name": "Ring",
            "country": "Test",
            "locality": "Test",
            "length_m": 1000.0,
            "source": "test",
            "corners": [
                {"number": 1, "x": 0.0, "y": 0.0, "distance_m": 30.0},   # near start/finish wrap!
                {"number": 2, "x": 100.0, "y": 0.0, "distance_m": 120.0}, # close adjacent corner!
            ],
            "geometry": [],
        }
    )
    duck.upsert_df(
        "laps",
        pd.DataFrame([_base_lap(lap_number=2, driver_code="VER", track_status="1")]),
    )
    # Stopped sample at 0 km/h on lap 1 + clean moving samples on lap 2 wrapped around 0/1000m
    tel_rows = [
        {"driver_code": "VER", "lap_number": 1, "distance_m": 990.0, "speed_kmh": 0.0, "brake": True, "x": np.nan, "y": np.nan},
    ]
    for d, spd in [(940.0, 260.0), (980.0, 230.0), (10.0, 150.0), (30.0, 120.0), (50.0, 140.0), (65.0, 180.0), (88.0, 190.0), (120.0, 110.0), (140.0, 150.0), (200.0, 240.0)]:
        tel_rows.append({"driver_code": "VER", "lap_number": 2, "distance_m": d, "speed_kmh": spd, "brake": False, "x": np.nan, "y": np.nan})
    eng = CircuitIntelligenceEngine(sqlite, duck)
    n = eng.build_corner_metrics_for_race(2024, 1, "ring", pd.DataFrame(tel_rows))
    assert n == 2
    cms = {r["corner_number"]: r for r in duck.query("SELECT * FROM corner_metrics")}
    for c in (1, 2):
        assert cms[c]["entry_speed_p50"] is not None and cms[c]["entry_speed_p50"] > 0.0
        assert cms[c]["min_speed_p50"] <= cms[c]["entry_speed_p50"]
        assert cms[c]["min_speed_p50"] <= cms[c]["exit_speed_p50"]


def test_b23_b24_b34_key_moments_openf1_shift_and_session_scoping(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "km.duckdb", tmp_path / "pq")
    duck.query(
        "INSERT INTO races (season, round_number, race_name, circuit_id, circuit_name, country, locality, race_date, status) VALUES (2024, 1, 'Test GP', 'c', 'C', 'X', 'Y', '2024-03-02', 'COMPLETED')"
    )
    laps = [
        _base_lap(driver_code="VER", lap_number=10, stint=1, compound="SOFT", tyre_life=10, lap_start_time_s=900.0),
        # OpenF1 shifted pit-in lap: compound/stint/tyre_life ALREADY updated to HARD/stint 2/life 1
        _base_lap(driver_code="VER", lap_number=11, stint=2, compound="HARD", tyre_life=1, is_pit_in_lap=True, pit_duration_ms=22000.0, track_status="2.0", lap_start_time_s=990.0),
        _base_lap(driver_code="VER", lap_number=12, stint=2, compound="HARD", tyre_life=2, is_pit_out_lap=True, lap_start_time_s=1080.0),
    ]
    # Add 5 cars with >300s pit duration on lap 11 to trigger unflagged red-flag stoppage detection
    for i, drv in enumerate(["A1", "A2", "A3", "A4", "A5"]):
        laps.append(_base_lap(driver_code=drv, lap_number=11, stint=1, is_pit_in_lap=True, pit_duration_ms=600_000.0, lap_start_time_s=990.0))
    duck.upsert_df("laps", pd.DataFrame(laps))
    duck.query(
        "INSERT INTO overtakes (overtake_id, season, round_number, lap_number, event_time_s, attacker, defender, new_position, event_class, is_genuine_on_track) VALUES ('OVT1', 2024, 1, 10, 920.0, 'VER', 'HAM', 1, 'GENUINE_ON_TRACK', TRUE)"
    )
    km = KeyMomentsEngine(duck)
    race_km = km.get_key_moments(2024, 1, session_code="R")
    assert race_km["supported"] is True and race_km["abstained"] is False
    ver_pit = next(m for m in race_km["moments"] if m["kind"] == "pit" and m["driver_code"] == "VER")
    assert ver_pit["facts"]["compound"] == "SOFT"
    assert ver_pit["facts"]["compound_after"] == "HARD"
    assert ver_pit["facts"]["tyre_age_laps"] == 10
    assert "Yellow flag" in ver_pit["facts"]["in_lap_flags"]
    assert "Red flag / stoppage" in ver_pit["facts"]["in_lap_flags"]

    # Qualifying must NOT leak Race overtakes
    quali_km = km.get_key_moments(2024, 1, session_code="Q")
    assert quali_km["counts"]["overtakes"] == 0
    assert quali_km["supported"] is False and quali_km["abstained"] is True


def test_b35_driver_profiles_no_fabricated_scores(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "dp.duckdb", tmp_path / "pq")
    duck.upsert_df(
        "session_results",
        pd.DataFrame([
            {"season": 2024, "round_number": 1, "session_code": "R", "driver_code": "ZZZ", "driver_number": 99, "driver_name": "NoLaps", "constructor_id": "t", "constructor_name": "T", "grid_position": 20, "position": 20, "status": "DNS", "points": 0.0, "laps_completed": 0, "source": "test"},
        ]),
    )
    DriverConstructorIntelligence(duck).build_driver_profiles(2024)
    p = duck.query("SELECT * FROM driver_profiles WHERE driver_code='ZZZ'")[0]
    assert p["sample_laps"] == 0
    for col in (
        "race_pace_z", "consistency_score", "braking_score",
        "high_speed_corner_score", "low_speed_corner_score",
        "traction_exit_score", "tyre_management_score", "traffic_management_score",
    ):
        assert p[col] is None, f"{col} should be None when sample_laps == 0, got {p[col]}"


def test_b26_strategy_fia_rule_and_tyre_negative_slope_clamp(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "st.duckdb", tmp_path / "pq")
    duck.query("INSERT INTO races (season, round_number, race_name, circuit_id, circuit_name, country, locality, race_date, status, total_laps) VALUES (2024, 1, 'T', 'c', 'C', 'X', 'Y', '2024-03-01', 'COMPLETED', 20)")
    laps = [_base_lap(driver_code="VER", lap_number=ln, lap_time_ms=90000.0 - ln * 80.0, compound="MEDIUM", tyre_life=ln) for ln in range(1, 21)]
    duck.upsert_df("laps", pd.DataFrame(laps))

    fc = TyreIntelligenceEngine(duck).forecast_stint("MEDIUM", 25, 90000.0, horizon_laps=6, circuit_id="c")
    assert fc["deg_fuel_adjusted_p50_ms"] >= 0.0

    sim = StrategySimulator(duck).simulate_race_strategy(2024, 1, "VER", pit_stops=[], from_lap=5, n_monte_carlo=10)
    assert sim["supported"] is True
    assert sim["fia_two_compound_compliant"] is False
    assert len(sim["regulatory_warnings"]) == 1
    assert sim["assumptions"]["base_pace_is_causal"] is True
    assert sim["assumptions"]["paired_field_simulation"] is True


def test_b22_b29_b30_research_studies_fixes(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck = DuckStore(tmp_path / "res.duckdb", tmp_path / "pq")
    # RES-004: lowercase "+1 lap" must be included, "Formation lap" excluded
    res_rows = []
    for rnd in (1, 2, 3):
        for i in range(12):
            res_rows.append({
                "season": 2024, "round_number": rnd, "session_code": "R",
                "driver_code": f"D{i:02d}", "driver_number": i + 1, "driver_name": f"D{i}",
                "constructor_id": f"c{i % 2}", "constructor_name": f"C{i % 2}",
                "grid_position": i + 1, "position": i + 1,
                "status": "+1 lap" if i >= 6 else "Finished",
                "points": 0.0, "laps_completed": 50, "source": "test",
            })
    duck.upsert_df("session_results", pd.DataFrame(res_rows))

    # RES-005: same round_number=1 across 2022, 2023, 2024 at bahrain -> must report 3 races, not 1!
    duck.query("INSERT INTO races (season, round_number, race_name, circuit_id, circuit_name, country, locality, race_date, status) VALUES (2022, 1, 'B', 'bahrain', 'B', 'X', 'Y', '2022-03-01', 'COMPLETED'), (2023, 1, 'B', 'bahrain', 'B', 'X', 'Y', '2023-03-01', 'COMPLETED'), (2024, 1, 'B', 'bahrain', 'B', 'X', 'Y', '2024-03-01', 'COMPLETED'), (2024, 2, 'J', 'jeddah', 'J', 'X', 'Y', '2024-03-09', 'COMPLETED')")
    enc_rows = [
        {"encounter_id": f"E-{s}-{r}-{k}", "season": s, "round_number": r, "circuit_id": c, "attacker": "VER", "defender": "HAM", "tyre_age_delta": 6 if k % 2 == 0 else 0, "converted": k % 2 == 0, "defended": k % 2 == 1, "event_class": "CONVERTED_PASS" if k % 2 == 0 else "SUCCESSFUL_DEFENCE"}
        for s, r, c in [(2022, 1, "bahrain"), (2023, 1, "bahrain"), (2024, 1, "bahrain"), (2024, 2, "jeddah")]
        for k in range(5)
    ]
    enc_rows.append({"encounter_id": "E-CENS", "season": 2024, "round_number": 1, "circuit_id": "bahrain", "attacker": "VER", "defender": "HAM", "tyre_age_delta": 6, "converted": False, "defended": False, "event_class": "INTERRUPTED_PIT"})
    duck.upsert_df("competitive_encounters", pd.DataFrame(enc_rows))

    eng = ResearchPublicationEngine(sqlite, duck)
    s1 = eng._study_tyre_freshness_conversion()
    assert s1["results"]["censored_encounters"] == 1
    assert s1["results"]["resolved_encounters"] == 20

    s4 = eng._study_qualifying_to_race_translation()
    assert s4["sample_size"] == 36  # all +1 lap rows included

    s5 = eng._study_circuit_encounter_conversion_gap()
    by_circ = {r["circuit_id"]: r for r in s5["results"]["circuits"]}
    assert by_circ["bahrain"]["races"] == 3


def test_b33_b36_features_audit_backtester_and_student_t(tmp_path: Path) -> None:
    # B33: closing_rate_s only when trailing same defender (need >=6 laps for dataset builder)
    laps = []
    for ln, order in [
        (1, ["A", "B", "C"]),
        (2, ["A", "B", "C"]),
        (3, ["A", "B", "C"]),
        (4, ["A", "C", "B"]),
        (5, ["A", "C", "B"]),
        (6, ["A", "C", "B"]),
    ]:
        for pos, drv in enumerate(order, start=1):
            laps.append(_base_lap(lap_number=ln, driver_code=drv, position=pos, interval_s=0.0 if pos == 1 else 0.9, lap_time_ms=90000.0))
    res = pd.DataFrame([{"season": 2024, "round_number": 1, "driver_code": d, "grid_position": i, "position": i} for i, d in enumerate(["A", "B", "C"], 1)])
    races = pd.DataFrame([{"season": 2024, "round_number": 1, "total_laps": 50}])
    ovt = build_overtake_dataset(pd.DataFrame(laps), res, races)
    # On lap 4, B is trailing C (previously trailed A -> different defender!) -> closing_rate_s must be NaN
    row_l4 = ovt[(ovt["lap_number"] == 4) & (ovt["attacker"] == "B")].iloc[0]
    assert pd.isna(row_l4["closing_rate_s"])
    # On lap 5, B trailed C on both lap 4 and lap 5 -> closing_rate_s IS populated (0.0)
    row_l5 = ovt[(ovt["lap_number"] == 5) & (ovt["attacker"] == "B")].iloc[0]
    assert pd.notna(row_l5["closing_rate_s"]) and row_l5["closing_rate_s"] == pytest.approx(0.0)

    # B33: conditional_green excludes >300s target spikes
    laps_g = [
        _base_lap(lap_number=2, driver_code="A", lap_time_ms=90000.0),
        _base_lap(lap_number=3, driver_code="A", lap_time_ms=450000.0),
    ]
    assert build_laptime_dataset(pd.DataFrame(laps_g), races, mode="conditional_green").empty

    # B33: outcome dataset excludes terminal checkered-flag laps (>= 0.98 progress)
    out = build_outcome_dataset(
        pd.DataFrame([
            _base_lap(lap_number=45, driver_code="A"),
            _base_lap(lap_number=49, driver_code="A"),
            _base_lap(lap_number=50, driver_code="A"),
        ]),
        res,
        races,
    )
    assert len(out) == 1 and int(out.iloc[0]["lap_number"]) == 45
    assert (out["race_progress_pct"] < 0.98).all()

    # B36: CHECK-10 catches race_progress_pct leakage
    df_leak = pd.DataFrame({
        "race_key": ["2024-01"] * 10 + ["2024-02"] * 10,
        "lap_number": list(range(1, 11)) * 2,
        "scheduled_total_laps": [50] * 20,
        "actual_completed_laps": [25] * 10 + [50] * 10,
        "race_progress_pct": [x / 25.0 for x in range(1, 11)] + [x / 50.0 for x in range(1, 11)],
        "forecast_ts_s": [float(x) for x in range(1, 11)] * 2,
        "outcome_ts_s": [float(x + 2) for x in range(1, 11)] * 2,
    })
    rep = audit_no_leakage(
        df_leak, ["race_progress_pct"], "forecast_ts_s", "outcome_ts_s", "race_key",
        np.arange(10), np.array([], dtype=int), np.arange(10, 20),
        holdout_guard_db=HoldoutAuditDB(tmp_path / "h.db"), raise_on_failure=False,
    )
    assert rep["checks"]["CHECK-10"]["status"] == "FAILED"

    # B36: calibrated probability band & Student-t critical value
    lo, hi, src = _calibrated_probability_band(0.6, {"metrics": {"val_brier": 0.04}})
    assert src == "empirical_brier_rmse" and lo == pytest.approx(0.4, abs=1e-3) and hi == pytest.approx(0.8, abs=1e-3)
    ci_t = race_block_brier_ci(
        np.array(["R1"] * 6 + ["R2"] * 6 + ["R3"] * 6),
        np.array([0, 1] * 9),
        np.array([0.2, 0.7] * 3 + [0.4, 0.6] * 3 + [0.1, 0.9] * 3),
    )
    assert ci_t["df"] == 2 and ci_t["t_critical"] > 4.0  # t_{0.975, df=2} = 4.3027


def test_data_invariants_script_catches_and_passes(tmp_path: Path) -> None:
    duck_path = tmp_path / "inv.duckdb"
    sql_path = tmp_path / "inv.db"
    duck = DuckStore(duck_path, tmp_path / "pq")
    sqlite = SQLiteStore(sql_path)

    # Clean DB passes all invariants
    clean = check_invariants(duck_path, sql_path, tmp_path / "pq")
    assert clean["passed"] is True and clean["failed_count"] == 0

    # Inject violations into incidents (INV-01), overtakes (INV-02, INV-05), driver_profiles (INV-06)
    duck.query("INSERT INTO incidents (incident_id, season, round_number, incident_type, evidence_text) VALUES ('I1', 2024, 1, 'RED_FLAG_INCIDENT', 'CHEQUERED FLAG')")
    duck.query("INSERT INTO overtakes (overtake_id, encounter_id, season, round_number, event_class, is_genuine_on_track, origin_corner, completion_corner) VALUES ('O1', 'NO_SUCH_ENC', 2024, 1, 'OPENING_LAP', FALSE, 1, 1)")
    duck.query("INSERT INTO driver_profiles (season, driver_code, sample_laps, braking_score) VALUES (2024, 'BAD', 0, 0.5)")

    bad = check_invariants(duck_path, sql_path, tmp_path / "pq")
    by_id = {c["id"]: c for c in bad["checks"]}
    assert bad["passed"] is False
    assert by_id["INV-01"]["status"] == "FAIL"
    assert by_id["INV-02"]["status"] == "FAIL"
    assert by_id["INV-05"]["status"] == "FAIL"
    assert by_id["INV-06"]["status"] == "FAIL"
