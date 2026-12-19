from __future__ import annotations

"""
Regression, Adversarial & Invariance Tests for APEX Flagship Scientific Programmes (P1-P4).
"""

import json
from pathlib import Path

import numpy as np
import pytest

from research_programmes.data_sandbox import HoldoutAccessViolation, ReadOnlyDevSandbox
from research_flagship.common import (
    MAX_ALLOWED_READINESS,
    compute_corner_windows,
    load_dev_race_catalog,
    load_driver_lap_telemetry,
    resolve_season_layout,
)
from research_flagship.p1_counterfactual_corner import (
    CornerIntervention,
    _integrate_counterfactual_path,
    identify_driver_envelope,
    simulate_corner_counterfactual,
)
from research_flagship.p2_historical_corner_registry import _benjamini_yekutieli, _kleinman_beta_binomial
from research_flagship.p3_overtake_origin import _detect_gap_changepoint_bic


def test_sandbox_firewall_and_verified_scheduled_distances():
    sb = ReadOnlyDevSandbox()
    assert len(sb.quarantined_races) >= 25
    with pytest.raises(HoldoutAccessViolation):
        sb.assert_dev_race(2025, 24)
    with pytest.raises(HoldoutAccessViolation):
        load_driver_lap_telemetry(sb, 2026, 1)

    cat, vers = load_dev_race_catalog(sb)
    assert len(cat) == 90
    assert (cat["scheduled_distance_source"] == "DB_RACES_TOTAL_LAPS").all()
    assert int(cat["has_telemetry_parquet"].sum()) == 90
    # Verify non-overlapping Voronoi windows even for ultra-tight Bahrain T1->T2 complex
    lay = resolve_season_layout(vers, "bahrain", 2022)
    assert lay is not None
    wins = compute_corner_windows(lay["corners"], float(lay["length_m"]))
    for i in range(len(wins) - 1):
        assert wins[i].s_entry_m < wins[i].apex_m < wins[i].s_exit_m
        assert wins[i].s_exit_m <= wins[i + 1].s_entry_m + 1e-6


def test_p1_counterfactual_identity_invariance_and_infeasibility_tradeoff():
    sb = ReadOnlyDevSandbox()
    _, vers = load_dev_race_catalog(sb)
    # Zero perturbation MUST preserve exact observed trajectory (0.0000s total delta)
    zero_res = simulate_corner_counterfactual(
        sb, vers, 2024, 1, "bahrain", "VER", 20, 1, CornerIntervention(), n_mc=5, seed=42
    )
    assert zero_res["status"] == "OK"
    cf0 = zero_res["counterfactual_result"]
    assert abs(cf0["dt_total_s"]) < 1e-9
    assert abs(cf0["exit_speed_delta_kmh"]) < 1e-9
    assert cf0["physically_feasible_nominal"] is True

    # Extreme +25 km/h entry overshoots hairpin braking and triggers infeasibility + negative exit delta
    hot_res = simulate_corner_counterfactual(
        sb, vers, 2024, 1, "bahrain", "VER", 20, 1, CornerIntervention(delta_entry_speed_kmh=25.0), n_mc=5, seed=42
    )
    assert hot_res["status"] == "OK"
    cf_hot = hot_res["counterfactual_result"]
    assert cf_hot["physically_feasible_nominal"] is False
    assert cf_hot["infeasibility_reason"] == "BRAKING_SATURATION_APEX_OVERSHOOT"
    assert cf_hot["exit_speed_delta_kmh"] < -5.0


def test_p1_infeasible_apex_grip_detection():
    s_grid = np.arange(0.0, 400.0 + 1e-6, 5.0)
    v_obs = np.full_like(s_grid, 30.0)
    ax_obs = np.zeros_like(s_grid)
    # Sharp curvature apex requiring lateral accel near grip ceiling
    kap = np.zeros_like(s_grid)
    kap[30:50] = 0.025  # at v=30m/s, ay=22.5 m/s^2 (~2.3g)
    th_obs = np.ones_like(s_grid)
    br_obs = np.zeros_like(s_grid)

    sb = ReadOnlyDevSandbox()
    tel = load_driver_lap_telemetry(sb, 2024, 1, "VER")
    env = identify_driver_envelope(tel, 2024, 1, "bahrain", "VER")
    out = _integrate_counterfactual_path(
        s_grid, v_obs, ax_obs, kap, th_obs, br_obs, 40, 55, env,
        CornerIntervention(delta_min_speed_kmh=35.0),  # +35 km/h -> ~40 m/s^2 lateral -> exceeds grip!
        env.p_eff_over_m_w_per_kg, env.k_drag_inv_m, grip_scale=1.0,
    )
    assert out["feasible"] is False
    assert out["infeasibility_reason"] == "EXCEEDS_LATERAL_APEX_GRIP"


def test_p2_empirical_bayes_bounds_and_by_fdr():
    k = np.array([10, 5, 0, 40])
    n = np.array([50, 25, 600, 100])
    a0, b0, post = _kleinman_beta_binomial(k, n, min_n=10)
    assert a0 > 0.0 and b0 > 0.0
    assert np.all((post > 0.0) & (post < 1.0))
    adj, sig = _benjamini_yekutieli([0.0001, 0.04, 0.25], alpha=0.05)
    assert sig[0] is True and sig[2] is False


def test_p3_bic_changepoint_detector_distinguishes_inflection_from_flat():
    u = np.linspace(-1600.0, 0.0, 81)
    # Piecewise inflection at u=-600 (flat gap 1.5s then steady -1.5 s/km close)
    g_inf = 1.5 - 0.0015 * np.maximum(0.0, u + 600.0)
    res_inf = _detect_gap_changepoint_bic(u, g_inf)
    assert res_inf["changepoint_detected"] is True
    assert -800.0 <= res_inf["u_origin_m"] <= -400.0

    # Pure constant-gap flat sequence -> no inflection
    rng = np.random.default_rng(7)
    g_flat = 1.2 + rng.normal(0.0, 0.02, size=len(u))
    res_flat = _detect_gap_changepoint_bic(u, g_flat)
    assert res_flat["changepoint_detected"] is False


def test_persisted_flagship_artifacts_governance_and_monotonicity():
    syn_file = Path(__file__).resolve().parents[1] / "results" / "flagship_scientific_synthesis.json"
    reg_file = Path(__file__).resolve().parents[1] / "results" / "corner_intelligence_registry.json"
    if not syn_file.exists() or not reg_file.exists():
        pytest.skip("Run run_all_flagship_programmes.py first to verify persisted outputs.")

    syn = json.loads(syn_file.read_text(encoding="utf-8"))
    reg = json.loads(reg_file.read_text(encoding="utf-8"))
    assert syn["readiness_status"] == MAX_ALLOWED_READINESS == "RESEARCH_ONLY"
    assert syn["sealed_holdout_excluded"] is True
    assert reg["readiness_status"] == "RESEARCH_ONLY"
    assert reg["coverage_audit_counts"].get("OBSERVABLE_TRUE_ZERO", 0) > 0
    assert reg["coverage_audit_counts"].get("UNOBSERVABLE_NO_COVERAGE", 0) > 0
    p4_val = syn["programmes"]["P4_predictive_intelligence"]["multi_horizon_overtaking"]["dev_val_full_2025_r1_22"]
    assert p4_val["coherent_hgbc_monotonicity_violations"] == 0
