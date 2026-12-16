"""
Permanent Regression Test Suite covering:
- All 7 External Audit #1 defects.
- All 5 External Audit #2 defect clusters.
- All 7 External Audit #3 targeted defects (zero-width corner conservation,
  5-95m boundary extrapolation rejection, negative P/m & CdA/m physical rejection,
  short-race sched_laps=10 pipeline, rival pit-stop validation on sched_laps=20,
  end-to-end comp_deg_std uncertainty propagation).
"""
import os, sys
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from apex_math.risk_and_uncertainty import compute_var_cvar_upper
from apex_math.pkg01_overtaking import AbstentionGate, EncounterState, build_feature_vector
from apex_math.pkg02_corner_physics import CornerDef, build_segments, decompose_delta, estimate_observable_longitudinal_ratios
from apex_math.pkg03_tyre_deg import HierarchicalTyreModel
from apex_math.pkg04_laptime_ssm import LapObs, StudentTSwitchingPaceFilter
from apex_math.pkg05_strategy import CompoundProf, RegulatoryAssumptions, StratCand, evaluate_strategies, is_strategy_fia_valid
from apex_math.pkg06_driver_car import DriverConstructorSeparator
from apex_math.pkg07_race_sim import CarCfg, simulate_race
from apex_math.end_to_end_pipeline import run_integrated_race_pipeline


# --- Audit #1 Regressions ---
def test_a1_defect1_exact_empirical_var_cvar():
    v90, cv90 = compute_var_cvar_upper(np.array([0.0, 100.0]), alpha=0.90)
    assert np.isclose(v90, 100.0, atol=1e-12) and np.isclose(cv90, 100.0, atol=1e-12)


def test_a1_defect2_exact_segment_boundary_integration():
    d = np.linspace(0.0, 100.0, 21)
    tot_dt, _, segs = decompose_delta(d, np.full_like(d, 10.0), d, np.full_like(d, 20.0), [CornerDef(1, 51.0, 13.0, 13.0)], 100.0, step_m=5.0)
    assert np.isclose(tot_dt, 5.0, atol=1e-12)
    assert np.isclose(sum(s.delta_t_s for s in segs), 5.0, atol=1e-12)


def test_a1_defect3_out_of_range_pit_lap():
    profs = {"SOFT": CompoundProf("SOFT", -1.0, 0.1, 0.02, 15, 0.02), "HARD": CompoundProf("HARD", 0.0, 0.03, 0.01, 30, 0.01)}
    res = evaluate_strategies([StratCand("L99", "SOFT", ((99, "HARD"),))], profs, sched_laps=10, n_mc=30)
    assert res[0].fia_valid is False


def test_a1_defect4_disconnected_component_contrast():
    mod = DriverConstructorSeparator().fit(["D1", "D2", "D3", "D4"] * 5, ["T1", "T1", "T2", "T2"] * 5, np.array([0.1, 0.2, 0.5, 0.6] * 5))
    raised = False
    try:
        mod.contrast("D1", "D3")
    except ValueError:
        raised = True
    assert raised


def test_a1_defect5_all_dnf_lap1():
    cars = [CarCfg(f"D{i}", i + 1, 90.0, "MEDIUM", ((5, "HARD"),), dnf_prob=1.0) for i in range(10)]
    dists = simulate_race(cars, {"MEDIUM": 0.0, "HARD": 0.0}, {"MEDIUM": 0.05, "HARD": 0.03}, sched_laps=10, n_sims=20)
    assert all(d.win_prob == 0.0 and d.top10_prob == 0.0 and d.exp_points == 0.0 and d.no_result_race_prob == 1.0 for d in dists)


def test_a1_defect6_nan_tyre_age_and_fixed_covariate():
    st = EncounterState("R1", 10, 50, "DB_RACES_TOTAL_LAPS", 0.8, 0.2, 0.2, float("nan"), 12.0, 0.1, True, 2)
    assert "MISSING_CRITICAL_FEATURE" in AbstentionGate().check(st)
    st_ok = EncounterState("R1", 10, 50, "DB_RACES_TOTAL_LAPS", 0.8, 0.3, 0.2, 5.0, 12.0, 0.1, True, 2)
    assert np.array_equal(build_feature_vector(st_ok, 0, freeze_covariates=True), build_feature_vector(st_ok, 4, freeze_covariates=True))


def test_a1_defect7_sc_init_missing_follower_mixture():
    f = StudentTSwitchingPaceFilter()
    f.update(LapObs(1, 1, 160.0, None, "SC"))
    assert f.x_mean is None and f.predict_next(1, None).abstained
    f.update(LapObs(2, 1, 90.0, None, "GREEN"))
    assert f.predict_next(4, None).abstained
    pg = f.predict_next(1, None, cohort="CONDITIONAL_GREEN")
    pu = f.predict_next(1, None, cohort="UNCONDITIONAL", pit_prob=0.05, pit_loss=21.0)
    assert pg.pi80_s[1] < pu.pi80_s[1] < pg.pi80_s[1] + 21.0


# --- Audit #2 Regressions ---
def test_a2_pkg05_fractional_pit_lap_and_event_rules():
    assert is_strategy_fia_valid("SOFT", [(2.5, "HARD")], 10) is False
    assert is_strategy_fia_valid("SOFT", [(True, "HARD")], 10) is False
    assert is_strategy_fia_valid("SOFT", [(3, "BOGUS_TYRE")], 10) is False
    assert is_strategy_fia_valid("SOFT", [(3, "HARD")], 10) is True
    assert is_strategy_fia_valid("SOFT", [], 19, rules=RegulatoryAssumptions(is_sprint_session=True)) is True


def test_a2_pkg04_invalid_obs_and_bogus_cohort_and_elapsed_laps():
    f = StudentTSwitchingPaceFilter()
    assert f.update(LapObs(1, 0, -10.0, None)) is False
    assert f.x_mean is None
    assert f.predict_next(1, None).abstained
    raised = False
    try:
        f.predict_next(1, None, cohort="BOGUS")
    except ValueError:
        raised = True
    assert raised
    f.update(LapObs(2, 1, 90.0, None, "GREEN"))
    f.update(LapObs(3, 1, 130.0, None, "SC"))
    f.update(LapObs(4, 1, 90.2, None, "GREEN"))
    assert f.last_green_lap_ == 4
    raised_ord = False
    try:
        f.update(LapObs(4, 1, 90.1, None, "GREEN"))
    except ValueError:
        raised_ord = True
    assert raised_ord


def test_a2_pkg03_unknown_compound_and_unseen_constructor():
    rng = np.random.default_rng(3)
    laps, ages, comps, teams, traf, times = [], [], [], [], [], []
    for t in ("TA", "TB"):
        for c, slp in (("SOFT", 0.10), ("HARD", 0.03)):
            for a in range(1, 15):
                laps.append(a + 2); ages.append(a); comps.append(c); teams.append(t); traf.append(0.0)
                times.append(90.0 - 0.06 * (a + 2) + slp * a + rng.normal(0, 0.1))
    m = HierarchicalTyreModel().fit(times, laps, ages, comps, teams, traf)
    unk = m.predict("HYPERSOFT_BOGUS", "UNKNOWN_TEAM", 5)
    assert unk.abstained is True and "UNSUPPORTED_COMPOUND" in unk.abstention_reasons and unk.extrapolation_warning is True
    seen = m.predict("SOFT", "TA", 8)
    unseen = m.predict("SOFT", "UNSEEN_TEAM", 8)
    assert not unseen.abstained and unseen.fallback_used == "COMPOUND_FIXED_EFFECT" and unseen.extrapolation_warning is True
    assert (unseen.statistical_ci90[1] - unseen.statistical_ci90[0]) > (seen.statistical_ci90[1] - seen.statistical_ci90[0])


def test_a2_pkg02_partial_coverage_and_constant_speed_rank_deficiency():
    d_part = np.linspace(40.0, 60.0, 11)
    raised = False
    try:
        decompose_delta(d_part, np.full_like(d_part, 20.0), d_part, np.full_like(d_part, 25.0), [CornerDef(1, 50.0, 10.0, 10.0)], 100.0)
    except ValueError:
        raised = True
    assert raised
    res_const = estimate_observable_longitudinal_ratios(np.full(20, 60.0), np.zeros(20))
    assert res_const.abstained is True and "RANK_DEFICIENT_DESIGN_MATRIX" in res_const.abstention_reasons


def test_a2_pkg07_two_driver_high_dnf_no_result_semantics():
    cars = [
        CarCfg("D1", 1, 90.0, "MEDIUM", ((50, "HARD"),), dnf_prob=0.5),
        CarCfg("D2", 2, 90.5, "MEDIUM", ((50, "HARD"),), dnf_prob=0.5),
    ]
    dists = simulate_race(cars, {"MEDIUM": 0.0, "HARD": 0.0}, {"MEDIUM": 0.05, "HARD": 0.03}, sched_laps=100, n_sims=100, seed=1)
    assert all(d.dnf_prob == 1.0 for d in dists)
    assert all(d.win_prob == 0.0 and d.podium_prob == 0.0 and d.exp_points == 0.0 for d in dists)
    assert all(d.no_result_race_prob == 1.0 for d in dists)


# --- Audit #3 Regressions ---
def test_a3_defect1_zero_width_duplicate_and_boundary_corners():
    # Exact counterexample: build_segments([CornerDef(1, 50, 0, 0)], 100) must total 100m, not 150m
    segs_zw = build_segments([CornerDef(1, 50.0, 0.0, 0.0)], 100.0)
    assert np.isclose(sum(s.s_end_m - s.s_start_m for s in segs_zw), 100.0, atol=1e-9)
    assert len(segs_zw) == 1 and segs_zw[0].s_start_m == 0.0 and segs_zw[0].s_end_m == 100.0

    # Duplicate corners and boundary apexes (0.0 and 100.0)
    for corners in [
        [CornerDef(1, 50.0, 10.0, 10.0), CornerDef(2, 50.0, 10.0, 10.0)],
        [CornerDef(1, 0.0, 10.0, 10.0), CornerDef(2, 100.0, 10.0, 10.0)],
        [CornerDef(1, 30.0, 50.0, 50.0), CornerDef(2, 35.0, 50.0, 50.0)],
    ]:
        segs = build_segments(corners, 100.0)
        assert np.isclose(sum(s.s_end_m - s.s_start_m for s in segs), 100.0, atol=1e-9)
        for i in range(len(segs) - 1):
            assert np.isclose(segs[i].s_end_m, segs[i + 1].s_start_m, atol=1e-9)


def test_a3_defect2_boundary_extrapolation_5_to_95m_rejected():
    d_5_95 = np.linspace(5.0, 95.0, 19)
    raised = False
    try:
        decompose_delta(d_5_95, np.full_like(d_5_95, 20.0), d_5_95, np.full_like(d_5_95, 25.0), [CornerDef(1, 50.0, 10.0, 10.0)], 100.0)
    except ValueError:
        raised = True
    assert raised, "5-95m trace on 100m circuit must be rejected for unsupported boundary extrapolation"


def test_a3_defect3_physically_invalid_negative_longitudinal_params_abstain():
    v = np.linspace(40.0, 85.0, 40)
    # Acceleration generated from negative P/m=-850, CdA/m=-0.0015, crr*g=-0.15
    a_neg = (-850.0) / v - 0.5 * 1.225 * (-0.0015) * (v ** 2) - (-0.15)
    res = estimate_observable_longitudinal_ratios(v, a_neg)
    assert res.abstained is True
    assert "PHYSICALLY_INVALID_PARAMETER_ESTIMATE" in res.abstention_reasons
    assert res.power_to_mass_w_per_kg is None


def test_a3_defect4_5_6_short_race_pipeline_and_opponent_validation_and_uncertainty():
    # sched_laps=10 must NOT crash with IndexError
    out10 = run_integrated_race_pipeline(sched_laps=10, seed=42)
    assert out10["abstained"] is False and np.isclose(out10["sum_win_prob"], 1.0, atol=1e-9)
    assert all(sd > 0.0 for sd in out10["propagated_deg_stds"].values())

    # sched_laps=20 must execute with valid rival pit stops (< 20)
    out20 = run_integrated_race_pipeline(sched_laps=20, seed=42)
    assert out20["abstained"] is False

    # sched_laps=1 on dry race has no feasible 2-compound strategy -> abstains cleanly
    out1 = run_integrated_race_pipeline(sched_laps=1, seed=42)
    assert out1["abstained"] is True and "NO_FEASIBLE_LEGAL_STRATEGY" in out1["abstention_reasons"]

    # PKG-07 directly rejects rival pit stop on lap 22 in a 20-lap race
    raised = False
    try:
        simulate_race(
            [CarCfg("EGO", 1, 90.0, "MEDIUM", ((10, "HARD"),)), CarCfg("RIVAL", 2, 90.2, "MEDIUM", ((22, "HARD"),))],
            {"MEDIUM": -0.4, "HARD": 0.0}, {"MEDIUM": 0.06, "HARD": 0.03}, sched_laps=20, n_sims=5,
        )
    except ValueError:
        raised = True
    assert raised, "PKG-07 must reject rival pit stop on lap 22 in a 20-lap race"


def test_a2_genuine_end_to_end_integration_and_abstention_propagation():
    out_abs = run_integrated_race_pipeline(target_compound_check="UNKNOWN_TYRE")
    assert out_abs["abstained"] is True
    out_low_deg = run_integrated_race_pipeline(true_soft_deg=0.05, true_med_deg=0.04, true_hard_deg=0.03, seed=42)
    out_high_deg = run_integrated_race_pipeline(true_soft_deg=0.28, true_med_deg=0.12, true_hard_deg=0.03, seed=42)
    assert not out_low_deg["abstained"] and not out_high_deg["abstained"]
    assert out_high_deg["selected_cvar90_s"] > out_low_deg["selected_cvar90_s"]




# --- Audit #4 (V4.4) Regression ---
def test_a4_pkg07_nan_offsets_and_negative_lap_durations_rejected():
    cars = [
        CarCfg("D1", 1, 90.0, "MEDIUM", ((5, "HARD"),)),
        CarCfg("D2", 2, 90.5, "MEDIUM", ((5, "HARD"),)),
    ]
    # 1. NaN compound pace offset MUST raise ValueError
    raised_nan = False
    try:
        simulate_race(cars, {"MEDIUM": float("nan"), "HARD": 0.0}, {"MEDIUM": 0.05, "HARD": 0.03}, sched_laps=10, n_sims=5)
    except ValueError:
        raised_nan = True
    assert raised_nan, "PKG-07 must reject NaN compound pace offsets"

    # 2. Physically impossible negative lap duration (base_pace_s + comp_off = -10.0s) MUST raise ValueError
    raised_neg = False
    try:
        simulate_race(cars, {"MEDIUM": -100.0, "HARD": 0.0}, {"MEDIUM": 0.05, "HARD": 0.03}, sched_laps=10, n_sims=5)
    except ValueError:
        raised_neg = True
    assert raised_neg, "PKG-07 must reject physically impossible negative lap durations"

    # 3. Negative compound degradation slope or negative pit loss MUST raise ValueError
    raised_deg = False
    try:
        simulate_race(cars, {"MEDIUM": 0.0, "HARD": 0.0}, {"MEDIUM": -0.05, "HARD": 0.03}, sched_laps=10, n_sims=5)
    except ValueError:
        raised_deg = True
    assert raised_deg, "PKG-07 must reject negative compound degradation slopes"

    raised_pit = False
    try:
        simulate_race(cars, {"MEDIUM": 0.0, "HARD": 0.0}, {"MEDIUM": 0.05, "HARD": 0.03}, sched_laps=10, pit_green=-5.0, n_sims=5)
    except ValueError:
        raised_pit = True
    assert raised_pit, "PKG-07 must reject negative pit loss"


def run_all():
    tests = [
        test_a1_defect1_exact_empirical_var_cvar,
        test_a1_defect2_exact_segment_boundary_integration,
        test_a1_defect3_out_of_range_pit_lap,
        test_a1_defect4_disconnected_component_contrast,
        test_a1_defect5_all_dnf_lap1,
        test_a1_defect6_nan_tyre_age_and_fixed_covariate,
        test_a1_defect7_sc_init_missing_follower_mixture,
        test_a2_pkg05_fractional_pit_lap_and_event_rules,
        test_a2_pkg04_invalid_obs_and_bogus_cohort_and_elapsed_laps,
        test_a2_pkg03_unknown_compound_and_unseen_constructor,
        test_a2_pkg02_partial_coverage_and_constant_speed_rank_deficiency,
        test_a2_pkg07_two_driver_high_dnf_no_result_semantics,
        test_a3_defect1_zero_width_duplicate_and_boundary_corners,
        test_a3_defect2_boundary_extrapolation_5_to_95m_rejected,
        test_a3_defect3_physically_invalid_negative_longitudinal_params_abstain,
        test_a3_defect4_5_6_short_race_pipeline_and_opponent_validation_and_uncertainty,
        test_a2_genuine_end_to_end_integration_and_abstention_propagation,
        test_a4_pkg07_nan_offsets_and_negative_lap_durations_rejected,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print(f"ALL {len(tests)} REGRESSION & INTEGRATION TESTS PASSED.")


if __name__ == "__main__":
    run_all()
