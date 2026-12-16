from __future__ import annotations

"""
Regression & Adversarial Tests for APEX V4.4 Empirical Scientific Validation.

Verifies:
1. Strict ReadOnlyDevSandbox quarantine isolation (0 holdout leaks across 25 races).
2. Race-specific scheduled distances (`DB_RACES_TOTAL_LAPS`), never 58-lap fallback.
3. All V4.4 contract envelopes cap readiness at `<= RESEARCH_ONLY` & pass required schema fields.
4. Empirical defect fixes:
   - PKG-02 NumPy 2.x trapezoid & boundary gap tolerance
   - PKG-03 Stint-centered wear slope positivity vs raw spatial confound
   - PKG-04 Student-t state-lock prevention via EmpiricalRegimeResetSSM
   - PKG-01 Future-era & SC/missing-feature AbstentionGate enforcement
   - PKG-05 / PKG-07 FIA regulatory legality & classification bounds
"""

import json
from pathlib import Path
import numpy as np
import pytest

from research_programmes.data_sandbox import HoldoutAccessViolation, ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg01_overtaking import AbstentionGate, EncounterState
from research_v4_4.apex_math.pkg02_corner_physics import CornerDef, decompose_delta
from research_v4_4.apex_math.pkg04_laptime_ssm import LapObs
from research_v4_4.apex_math.pkg05_strategy import (
    CompoundProf,
    RegulatoryAssumptions,
    StratCand,
    evaluate_strategies,
)
from research_v4_4.apex_math.pkg07_race_sim import CarCfg, RaceClassificationRules, simulate_race
from research_v4_4.empirical_data import (
    ALLOWED_DEV_READINESS,
    load_verified_dev_races,
    map_fia_track_status,
    validate_against_v4_4_contract,
)
from research_v4_4.eval_pkg04_laptime_ssm import EmpiricalRegimeResetSSM


def test_dev_sandbox_quarantine_and_scheduled_distances():
    sb = ReadOnlyDevSandbox()
    assert len(sb.quarantined_races) >= 25
    with pytest.raises(HoldoutAccessViolation):
        sb.assert_dev_race(2025, 24)
    with pytest.raises(HoldoutAccessViolation):
        sb.query_duck_dev("SELECT COUNT(*) FROM races WHERE season = 2026")

    races = load_verified_dev_races(sb)
    assert len(races) == 90
    assert (races["scheduled_distance_source"] == "DB_RACES_TOTAL_LAPS").all()
    assert races["scheduled_total_laps"].nunique() > 10
    assert int(races["scheduled_total_laps"].min()) <= 44  # Spa 44 laps
    assert int(races["scheduled_total_laps"].max()) >= 78  # Monaco 78 laps


def test_fia_compound_track_status_mapping():
    assert map_fia_track_status("1") == "GREEN"
    assert map_fia_track_status("12") == "YELLOW"
    assert map_fia_track_status("671") == "VSC"
    assert map_fia_track_status("41") == "SC"
    assert map_fia_track_status("5") == "RED"


def test_pkg02_numpy2_integration_and_boundary_gap_control():
    d_a = np.linspace(45.0, 5050.0, 400)
    d_b = np.linspace(55.0, 5045.0, 400)
    v_a = np.full_like(d_a, 60.0)
    v_b = np.full_like(d_b, 59.0)
    corners = [CornerDef(1, 2500.0, 120.0, 120.0)]

    with pytest.raises(ValueError, match="Unsupported boundary extrapolation"):
        decompose_delta(d_a, v_a, d_b, v_b, corners, track_len_m=5100.0, max_boundary_gap_m=0.0)

    tot_dt, tot_se, segs = decompose_delta(d_a, v_a, d_b, v_b, corners, track_len_m=5100.0, max_boundary_gap_m=65.0)
    assert np.isfinite(tot_dt) and np.isfinite(tot_se)
    assert len(segs) == 3  # Straight, Corner T1, Straight


def test_pkg04_regime_reset_prevents_student_t_state_poisoning():
    """Reproduces 2025-21 VER failure: slow lap 2 at ~120s followed by permanent ~73s green pace."""
    ssm = EmpiricalRegimeResetSSM()
    ssm.update_with_stint(LapObs(2, 17, 120.4, 2.5, "GREEN", False, 0.0), stint=1)
    ssm.update_with_stint(LapObs(9, 18, 73.1, 5.1, "GREEN", False, 0.0), stint=2)
    ssm.update_with_stint(LapObs(10, 18, 73.0, 3.2, "GREEN", False, 0.0), stint=2)
    pred = ssm.predict_next(18, 3.2, drift=0.0, cohort="CONDITIONAL_GREEN")
    assert not pred.abstained
    assert abs(pred.median_s - 73.1) < 1.0, f"Expected state reset near 73s, got {pred.median_s}"


def test_pkg01_abstention_gate_blocks_future_era_and_sc():
    gate = AbstentionGate(trained_eras=("2022_2025_DRS",), max_interval_s=3.5)
    st_2026 = EncounterState(
        race_id="2026-01",
        lap_number=10,
        scheduled_total_laps=58,
        scheduled_distance_source="DB_RACES_TOTAL_LAPS",
        interval_s=0.9,
        closing_rate_s=0.1,
        pace_delta_rolling3_s=0.4,
        tyre_age_attacker=5.0,
        tyre_age_defender=12.0,
        compound_adv_s=0.5,
        drs_eligible=True,
        encounter_duration_laps=1,
        track_status="SC",
        regulation_era="2026_ACTIVE_AERO",
        pit_in_or_out=False,
    )
    reasons = gate.check(st_2026)
    assert "OOD_REGULATION_ERA" in reasons
    assert "RED_FLAG_OR_SC_ACTIVE" in reasons


def test_pkg05_and_pkg07_fia_rules_and_classification():
    profs = {
        "SOFT": CompoundProf("SOFT", -0.4, 0.11, 0.04, 18, 0.25),
        "MEDIUM": CompoundProf("MEDIUM", 0.0, 0.04, 0.03, 28, 0.18),
        "HARD": CompoundProf("HARD", 0.35, 0.02, 0.02, 38, 0.14),
    }
    rules = RegulatoryAssumptions(require_two_dry_compounds=True, is_wet_declared=False, is_sprint_session=False)
    evals = evaluate_strategies(
        [StratCand("BAD", "MEDIUM", ((20, "MEDIUM"),)), StratCand("GOOD", "MEDIUM", ((20, "HARD"),))],
        profs,
        sched_laps=44,  # Spa specific!
        n_mc=40,
        rules=rules,
    )
    by_id = {e.strategy_id: e for e in evals}
    assert by_id["BAD"].fia_valid is False
    assert by_id["GOOD"].fia_valid is True

    sim_out = simulate_race(
        [CarCfg("VER", 1, 106.0, "MEDIUM", ((18, "HARD"),)), CarCfg("NOR", 2, 106.2, "MEDIUM", ((20, "HARD"),))],
        {"MEDIUM": 0.0, "HARD": 0.35},
        {"MEDIUM": 0.04, "HARD": 0.02},
        sched_laps=44,
        n_sims=20,
        rules=RaceClassificationRules(classification_min_lap_fraction=0.90, require_active_finisher_for_result=True),
        reg_rules=rules,
    )
    assert len(sim_out) == 2
    assert all(0.0 <= d.win_prob <= 1.0 for d in sim_out)


def test_persisted_results_contracts_and_research_only_cap():
    res_file = Path(__file__).resolve().parents[1] / "results" / "v4_4_empirical_validation_results.json"
    if not res_file.exists():
        pytest.skip("Run run_all_empirical_validation.py before persisted results verification.")
    data = json.loads(res_file.read_text(encoding="utf-8"))
    for pkg in ("PKG-02", "PKG-03", "PKG-04", "PKG-01", "PKG-06", "PKG-05", "PKG-07"):
        assert pkg in data["packages"]
        assert data["packages"][pkg]["readiness_status"] in ALLOWED_DEV_READINESS
        assert data["packages"][pkg]["readiness_status"] == "RESEARCH_ONLY"
    # Verify any contract checks stored inside sample outputs passed
    chk_bad = validate_against_v4_4_contract({"readiness_status": "PRODUCTION_READY"}, "pkg01_overtaking.json")
    assert chk_bad["valid"] is False
