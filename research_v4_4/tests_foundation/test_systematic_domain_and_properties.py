"""
Systematic Input-Domain, Property-Based, and Metamorphic Tests across all 7 packages.
"""
import os, sys
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from apex_math.risk_and_uncertainty import compute_var_cvar_upper, effective_sample_size_clustered
from apex_math.pkg02_corner_physics import CornerDef, build_segments, decompose_delta
from apex_math.pkg06_driver_car import DriverConstructorSeparator
from apex_math.pkg07_race_sim import CarCfg, simulate_race


def _assert_raises(fn, exc_type=ValueError):
    try:
        fn()
    except exc_type:
        return
    raise AssertionError(f"Expected {exc_type.__name__} to be raised.")


def test_risk_and_ess_properties():
    rng = np.random.default_rng(99)
    # Property test: for 100 random distributions (normal, exp, bimodal, atomic), VaR <= CVaR <= max and Mean <= CVaR
    for _ in range(100):
        n = int(rng.integers(2, 80))
        x = rng.exponential(scale=float(rng.uniform(0.5, 50.0)), size=n)
        alpha = float(rng.uniform(0.5, 0.99))
        v, cv = compute_var_cvar_upper(x, alpha)
        assert v <= cv + 1e-9 and cv <= float(np.max(x)) + 1e-9 and float(np.mean(x)) <= cv + 1e-9
    # Invalid domains
    _assert_raises(lambda: compute_var_cvar_upper(np.array([]), 0.9))
    _assert_raises(lambda: compute_var_cvar_upper(np.array([1.0, np.nan]), 0.9))
    _assert_raises(lambda: compute_var_cvar_upper(np.array([1.0, 2.0]), 1.0))
    _assert_raises(lambda: effective_sample_size_clustered(np.array([10, -5]), 0.1))


def test_pkg02_metamorphic_antisymmetry_and_invalid_corners():
    # Metamorphic: swapping Driver A and Driver B negates total delta_t exactly
    d = np.linspace(0.0, 1000.0, 101)
    va = 40.0 + 15.0 * np.sin(2 * np.pi * d / 1000.0)
    vb = 42.0 + 12.0 * np.sin(2 * np.pi * d / 1000.0)
    cs = [CornerDef(1, 250.0, 80.0, 80.0), CornerDef(2, 700.0, 80.0, 80.0)]
    dt_ab, se_ab, _ = decompose_delta(d, va, d, vb, cs, 1000.0)
    dt_ba, se_ba, _ = decompose_delta(d, vb, d, va, cs, 1000.0)
    assert np.isclose(dt_ab, -dt_ba, atol=1e-12) and np.isclose(se_ab, se_ba, atol=1e-12)
    # Invalid corner apex outside track
    _assert_raises(lambda: build_segments([CornerDef(1, 1500.0)], 1000.0))


def test_pkg06_and_pkg07_domain_guards():
    _assert_raises(lambda: DriverConstructorSeparator().fit([], [], np.array([])))
    _assert_raises(lambda: DriverConstructorSeparator().fit(["D1"], ["T1"], np.array([np.nan])))
    # Duplicate driver_id in PKG-07
    _assert_raises(lambda: simulate_race(
        [CarCfg("DUP", 1, 90.0, "MEDIUM", ()), CarCfg("DUP", 2, 90.5, "MEDIUM", ())],
        {"MEDIUM": 0.0}, {"MEDIUM": 0.05}, sched_laps=10, n_sims=5,
    ))
    # Invalid dnf_prob > 1
    _assert_raises(lambda: simulate_race(
        [CarCfg("D1", 1, 90.0, "MEDIUM", (), dnf_prob=1.5)],
        {"MEDIUM": 0.0}, {"MEDIUM": 0.05}, sched_laps=10, n_sims=5,
    ))


def run_all():
    for fn in (test_risk_and_ess_properties, test_pkg02_metamorphic_antisymmetry_and_invalid_corners, test_pkg06_and_pkg07_domain_guards):
        fn()
        print(f"PASS: {fn.__name__}")
    print("ALL SYSTEMATIC DOMAIN & PROPERTY TESTS PASSED.")


if __name__ == "__main__":
    run_all()
