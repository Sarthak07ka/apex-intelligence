from __future__ import annotations
import unittest
from apex.science_v5.championship_intelligence import (
    CalendarEvent, ChampionshipIntelligenceSimulator, ConstructorSpec, DriverSpec,
)


class TestV5ProgrammeFChampionshipIntelligence(unittest.TestCase):
    def _build_2026_style_11_team_grid(self):
        constructors = [
            ConstructorSpec("TEAM_01", 0.00, 0.04, {"HIGH_SPEED": -0.10, "STREET": 0.05}, 0.04, current_wcc_points=120.0),
            ConstructorSpec("TEAM_02", 0.14, 0.045, {"HIGH_SPEED": 0.05, "STREET": -0.12}, 0.045, current_wcc_points=108.0),
            ConstructorSpec("TEAM_03", 0.28, 0.04, {"HIGH_DOWNFORCE": -0.10}, 0.04, current_wcc_points=88.0),
        ] + [
            ConstructorSpec(f"TEAM_{k:02d}", 0.45 + 0.14 * (k - 4), 0.035, {}, 0.055, current_wcc_points=max(0.0, 50.0 - 6.0 * (k - 4)))
            for k in range(4, 12)
        ]  # 11 teams = 22 cars (2026+ FIA grid!)

        drivers = []
        for c in constructors:
            half_pts = c.current_wcc_points / 2.0
            drivers.append(DriverSpec(f"{c.constructor_id}_A", c.constructor_id, -0.08, 0.20, 0.02, current_wdc_points=half_pts + 4.0 if half_pts >= 4 else half_pts))
            drivers.append(DriverSpec(f"{c.constructor_id}_B", c.constructor_id, +0.08, 0.22, 0.025, current_wdc_points=half_pts - 4.0 if half_pts >= 4 else half_pts))

        cal = [
            CalendarEvent(r, f"CIRC_{r}", ("HIGH_SPEED", "STREET", "HIGH_DOWNFORCE")[r % 3], has_sprint=(r in (12, 16, 20)))
            for r in range(11, 23)
        ]
        return constructors, drivers, cal

    def test_01_exact_points_wdc_wcc_accounting_and_doubly_stochastic_conservation(self):
        constructors, drivers, cal = self._build_2026_style_11_team_grid()
        sim = ChampionshipIntelligenceSimulator()
        res = sim.simulate_season(constructors, drivers, cal, n_trials=400, is_regulation_reset=True, seed=42)
        inv = res["mathematical_invariants"]
        self.assertEqual(len(res["wdc_standings_forecast"]), 22)
        self.assertEqual(len(res["wcc_standings_forecast"]), 11)
        self.assertLess(inv["max_session_points_conservation_err"], 1e-6)
        self.assertLess(inv["max_wdc_wcc_accounting_identity_err"], 1e-6)
        self.assertAlmostEqual(inv["wdc_title_prob_sum"], 1.0, places=5)
        self.assertAlmostEqual(inv["wcc_title_prob_sum"], 1.0, places=5)
        self.assertLess(inv["wdc_doubly_stochastic_max_err"], 1e-6)
        self.assertLess(inv["wcc_doubly_stochastic_max_err"], 1e-6)

    def test_02_correlated_teammate_shocks_increase_wcc_uncertainty_and_upgrade_shifts_title_odds(self):
        constructors, drivers, cal = self._build_2026_style_11_team_grid()
        sim = ChampionshipIntelligenceSimulator()
        # Scenario: TEAM_02 brings a massive -0.35s/lap upgrade at Round 12!
        sens = sim.run_scenario_sensitivity_and_baseline_comparison(constructors, drivers, cal, upgrade_scenario={("TEAM_02", 12): -0.35}, n_trials=400)
        self.assertTrue(sens["correlation_captures_higher_wcc_uncertainty"], f"Correlated teammate shocks must widen WCC variance vs uncorrelated baseline: {sens}")
        self.assertEqual(sens["baseline_wcc_leader"]["constructor_id"], "TEAM_01")
        self.assertEqual(sens["upgrade_scenario_wcc_leader"]["constructor_id"], "TEAM_02")
