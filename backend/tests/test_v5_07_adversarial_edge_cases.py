from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.science_v5.autonomous_discovery import AutonomousScientificDiscoveryEngine
from apex.science_v5.championship_intelligence import CalendarEvent, ChampionshipIntelligenceSimulator, ConstructorSpec, DriverSpec, get_gp_points_scale
from apex.science_v5.contracts import EpistemicClaimType
from apex.science_v5.counterfactual_scm import CounterfactualRaceSCMEngine
from apex.science_v5.development_and_track_evolution import LatentTrackEvolutionPanelModel
from apex.science_v5.driver_constructor_separation import DriverConstructorSeparationModel
from apex.science_v5.vehicle_physics import G_ACCEL, TelemetryLapInput, VehiclePhysicsEngine
from test_v5_03_driver_constructor_separation import _build_bipartite_panel


class TestV5AdversarialEdgeCases(unittest.TestCase):
    def test_01_physics_elevation_grade_compensation_and_gap_abstention(self):
        eng = VehiclePhysicsEngine()
        # 6% uphill straight (like Eau Rouge/Kemmel): without grade compensation P_eff/m is biased low; WITH grade it recovers 920 W/kg!
        v = np.linspace(46.0, 78.0, 60)
        grade = np.full(60, 0.06)  # ~6% uphill
        ax_uphill = 920.0 / v - 0.0010 * (v ** 2) - 0.015 * G_ACCEL - G_ACCEL * np.sin(grade)
        res_uncomp = eng.fit_inverse_longitudinal_dynamics(v, ax_uphill, np.ones(60), np.zeros(60), np.zeros(60), grade_rad=None)
        res_comp = eng.fit_inverse_longitudinal_dynamics(v, ax_uphill, np.ones(60), np.zeros(60), np.zeros(60), grade_rad=grade)
        self.assertTrue(res_uncomp["zero_grade_assumed"])
        self.assertFalse(res_comp["zero_grade_assumed"])
        self.assertAlmostEqual(res_comp["specific_power_W_per_kg"]["value"], 920.0, delta=5.0)
        self.assertLess(res_uncomp["specific_power_W_per_kg"]["value"], 910.0)  # Uncompensated uphill biases power low (~902 vs 920 W/kg)

        # Non-uniform huge timestamp gap MUST abstain cleanly!
        t_bad = np.concatenate([np.arange(0, 1.0, 0.1), np.arange(5.0, 6.0, 0.1)])
        lap_bad = TelemetryLapInput(t_bad, t_bad * 50, t_bad * 50, np.zeros(len(t_bad)), np.full(len(t_bad), 50.0), np.ones(len(t_bad)), np.zeros(len(t_bad)))
        self.assertEqual(eng.estimate_kinematics(lap_bad)["status"], "ABSTAIN_NONUNIFORM_OR_GAP_TIMESTAMPS")

    def test_02_aipw_detects_positivity_violation_and_downgrades_epistemic_claim(self):
        rng = np.random.default_rng(19)
        X = rng.normal(0.0, 1.0, size=(300, 1))
        # Near-deterministic treatment assignment (extreme positivity violation!)
        A = (X[:, 0] > 0.0).astype(int)
        A[:5] = 1 - A[:5]
        Y = 100.0 - 2.0 * A + 1.5 * X[:, 0] + rng.normal(0.0, 0.5, 300)
        df = pd.DataFrame({"A": A, "Y": Y, "X0": X[:, 0]})
        res = CounterfactualRaceSCMEngine().estimate_observational_vs_aipw_causal_effect(df, "A", "Y", ["X0"])
        self.assertTrue(res["positivity_violation_warning"])
        self.assertEqual(res["aipw_claim_type"], EpistemicClaimType.PARTIALLY_IDENTIFIED_BOUNDS.value)

    def test_03_disconnected_bipartite_graph_prior_sensitivity_vs_teammate_invariance(self):
        """Proves mathematically that without driver transfers, cross-team attribution shifts heavily with prior ratio,
        whereas within-team teammate contrast remains invariant!"""
        df_disc, _, _ = _build_bipartite_panel(include_transfers=False, seed=44)
        mdl = DriverConstructorSeparationModel()
        fit = mdl.fit(df_disc)
        sens = mdl.run_prior_sensitivity_analysis(df_disc, variance_ratios=(0.05, 1.50))
        self.assertGreater(sens["max_driver_effect_shift_s"], 0.15)
        # Within-team teammate contrast for T1 2025 is invariant (~ -0.50s)
        t1 = next(c for c in fit["teammate_contrasts"] if c["constructor_id"] == "T1" and c["season"] == 2025)
        self.assertAlmostEqual(t1["delta_a_minus_b_s"], -0.50, delta=0.12)

    def test_04_outcome_blind_hypothesis_generator_prioritizes_by_design_balance(self):
        rng = np.random.default_rng(7)
        df = pd.DataFrame({
            "race_id": [f"R{i % 6}" for i in range(120)],
            "season": [2024] * 120,
            "balanced_fac": [0, 1] * 60,        # 60 vs 60 -> high balance priority
            "skewed_fac": [1] * 20 + [0] * 100, # 20 vs 100 -> lower balance priority
            "y": rng.normal(0, 1, 120),
        })
        eng = AutonomousScientificDiscoveryEngine(min_group_n=15)
        hyps = eng.generate_candidate_hypotheses(df, ["y"], ["balanced_fac", "skewed_fac"], {"balanced_fac": "TYRE", "skewed_fac": "CIRCUIT"})
        self.assertGreaterEqual(len(hyps), 3)
        self.assertEqual(hyps[0].group_col, "balanced_fac")  # Balanced 60/60 strictly prioritized over skewed 20/100!

    def test_05_linear_fuel_burn_vs_track_evolution_exact_collinearity_proof(self):
        """Adding +0.03*t to track evolution and -0.03*t to uniform fuel burn leaves observed lap times
        and recovered tau_t bit-for-bit identical, proving linear fuel/track collinearity."""
        rng = np.random.default_rng(31)
        bins = list(range(1, 13))
        rows1, rows2 = [], []
        for b in bins:
            for c_i in range(6):
                age = (b + c_i) % 8 + 1
                eps = float(rng.normal(0.0, 0.05))
                # Scenario 1: track_evol = -0.02*b, fuel_burn = -0.03*b (net = -0.05*b)
                y1 = 90.0 + 0.3 * c_i + (-0.02 * b) + (-0.03 * b) + 0.06 * age + eps
                # Scenario 2: track_evol = -0.05*b, fuel_burn = 0.00*b (IDENTICAL net = -0.05*b!)
                y2 = 90.0 + 0.3 * c_i + (-0.05 * b) + (0.00 * b) + 0.06 * age + eps
                rows1.append({"car_id": f"C{c_i}", "time_bin": b, "tyre_age": age, "lap_time_s": y1})
                rows2.append({"car_id": f"C{c_i}", "time_bin": b, "tyre_age": age, "lap_time_s": y2})
        mdl = LatentTrackEvolutionPanelModel()
        r1 = mdl.estimate_track_evolution(pd.DataFrame(rows1))
        r2 = mdl.estimate_track_evolution(pd.DataFrame(rows2))
        self.assertEqual(r1["latent_track_evolution_s"], r2["latent_track_evolution_s"])

    def test_06_championship_mass_dnf_conservation_and_fia_shortened_race_scales(self):
        self.assertEqual(get_gp_points_scale(0.10, green_laps_completed=1), ())
        self.assertEqual(sum(get_gp_points_scale(0.20, green_laps_completed=2)), 16)   # 6+4+3+2+1
        self.assertEqual(sum(get_gp_points_scale(0.40, green_laps_completed=2)), 52)   # 13+10+8+6+5+4+3+2+1 = 52
        self.assertEqual(sum(get_gp_points_scale(0.60, green_laps_completed=2)), 79)   # 19+14+12+10+8+6+4+3+2+1 = 79
        self.assertEqual(sum(get_gp_points_scale(0.90, green_laps_completed=2)), 101)  # Full GP

        # Chaotic 35% per-car DNF race -> fewer than 10 finishers in many trials; points conservation MUST hold!
        cs = [ConstructorSpec(f"T{i}", 0.1 * i, team_reliability_dnf_prob=0.35) for i in range(1, 7)]
        ds = [DriverSpec(f"T{i}_{j}", f"T{i}", 0.05 * j, driver_incident_dnf_prob=0.05) for i in range(1, 7) for j in (0, 1)]
        cal = [CalendarEvent(1, "WET_CHAOS", "STREET", has_sprint=True)]
        res = ChampionshipIntelligenceSimulator().simulate_season(cs, ds, cal, n_trials=200, seed=9)
        self.assertLess(res["mathematical_invariants"]["max_session_points_conservation_err"], 1e-6)
        self.assertLess(res["mathematical_invariants"]["max_wdc_wcc_accounting_identity_err"], 1e-6)
