from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.science_v5.contracts import IdentifiabilityStatus
from apex.science_v5.development_and_track_evolution import (
    BayesianOnlineChangePointDetector, ConstructorDevelopmentKalmanModel, LatentTrackEvolutionPanelModel,
)


class TestV5ProgrammeEDevelopmentAndTrackEvolution(unittest.TestCase):
    def test_01_bocpd_causally_detects_midseason_upgrade_step_and_stays_quiet_under_stationarity(self):
        rng = np.random.default_rng(505)
        rounds = list(range(1, 23))
        # Mid-season upgrade at Round 11: pace improves by -0.55s/lap!
        obs = np.concatenate([rng.normal(0.35, 0.08, 10), rng.normal(-0.20, 0.08, 12)])
        bocpd = BayesianOnlineChangePointDetector(hazard_rate=1.0 / 12.0, beta0=0.015)
        res = bocpd.run(rounds, obs, cp_prob_threshold=0.35)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(len(res["detected_changepoints"]) >= 1, f"Expected BOCPD to detect round 11 upgrade: {res}")
        est_r = res["detected_changepoints"][0]["estimated_shift_round"]
        self.assertIn(est_r, (10, 11, 12))

        # Stationary null sequence -> zero false structural change-points!
        obs_null = rng.normal(0.10, 0.08, 22)
        res_null = bocpd.run(rounds, obs_null, cp_prob_threshold=0.45)
        self.assertEqual(len(res_null["detected_changepoints"]), 0)

    def test_02_kalman_development_plus_circuit_suitability_beats_rolling3_and_static_mean(self):
        rng = np.random.default_rng(606)
        rounds = list(range(1, 25))
        archs = ["HIGH_SPEED", "STREET", "HIGH_DOWNFORCE"] * 8
        true_suit = {"HIGH_SPEED": -0.35, "STREET": +0.30, "HIGH_DOWNFORCE": +0.05}
        true_dev = np.linspace(0.35, -0.25, 24)
        y = np.array([true_dev[i] + true_suit[archs[i]] + float(rng.normal(0.0, 0.08)) for i in range(24)])

        res = ConstructorDevelopmentKalmanModel().filter_and_benchmark(rounds, y, archs)
        self.assertTrue(res["beats_rolling3_baseline"], f"Kalman should beat rolling-3 MA: {res}")
        self.assertTrue(res["beats_static_baseline"], f"Kalman should beat static mean: {res}")
        # Verify circuit suitability separation: HIGH_SPEED strictly faster than STREET!
        self.assertLess(res["estimated_circuit_suitability_s"]["HIGH_SPEED"], res["estimated_circuit_suitability_s"]["STREET"] - 0.35)

    def test_03_latent_track_evolution_recovers_nonlinear_grip_curve_and_discloses_fuel_collinearity(self):
        rng = np.random.default_rng(707)
        cars = [f"CAR_{i}" for i in range(1, 11)]
        car_base = {c: 90.0 + 0.25 * i for i, c in enumerate(cars)}
        bins = list(range(1, 16))
        # Nonlinear track evolution: rubbering-in early, then sudden brief shower at bins 9..11 (+1.4s)!
        true_tau = np.array([0.4, 0.25, 0.1, 0.0, -0.1, -0.18, -0.22, -0.25, 1.15, 1.35, 0.90, -0.30, -0.40, -0.45, -0.50])
        true_tau -= np.mean(true_tau)
        rows = []
        for b_idx, b in enumerate(bins):
            for c in cars:
                # Staggered pit stops give different tyre ages at the same time_bin -> separates deg from tau_t!
                age = (b + int(c.split("_")[1]) * 2) % 12 + 1
                lt = car_base[c] + true_tau[b_idx] + 0.065 * age + float(rng.normal(0.0, 0.10))
                rows.append({"car_id": c, "time_bin": b, "tyre_age": age, "lap_time_s": lt})
        res = LatentTrackEvolutionPanelModel().estimate_track_evolution(pd.DataFrame(rows))
        self.assertTrue(res["beats_no_evolution_baseline"])
        self.assertAlmostEqual(res["estimated_tyre_deg_s_per_lap"], 0.065, delta=0.015)
        corr = float(np.corrcoef(true_tau, np.array(res["latent_track_evolution_s"]))[0, 1])
        self.assertGreater(corr, 0.95)
        self.assertEqual(res["identifiability"], IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value)
