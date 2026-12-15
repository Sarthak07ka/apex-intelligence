from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.opponent_strategy import OpponentStrategyInferenceEngine
from apex.research_v4.race_outcome_sim import CoupledRaceOutcomeSimulator, DriverRaceState, FieldSimConfig
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster


class TestV4RaceSimTyreAndOpponent(unittest.TestCase):
    def test_01_coupled_race_sim_doubly_stochastic_and_beats_static_rps(self):
        grid = [
            DriverRaceState("D1_WORN", 1, 0.0, 92.2, "SOFT", 15, planned_pit_laps=(18,), next_compounds=("HARD",)),
            DriverRaceState("D2_WORN", 2, 1.4, 92.3, "SOFT", 15, planned_pit_laps=(19,), next_compounds=("HARD",)),
            DriverRaceState("D3_MID", 3, 3.0, 92.1, "MEDIUM", 12, planned_pit_laps=(28,), next_compounds=("HARD",)),
            DriverRaceState("D4_FAST", 4, 4.5, 91.1, "MEDIUM", 4, planned_pit_laps=(34,), next_compounds=("HARD",), attacking_skill=0.8),
            DriverRaceState("D5_SLOW", 5, 8.0, 92.9, "HARD", 10, planned_pit_laps=(36,), next_compounds=("MEDIUM",)),
            DriverRaceState("D6_SLOW", 6, 12.0, 93.3, "HARD", 10, planned_pit_laps=(38,), next_compounds=("MEDIUM",)),
        ]
        cfg = FieldSimConfig(current_lap=15, total_laps=48, circuit_overtaking_difficulty=0.35, seed=42)
        sim = CoupledRaceOutcomeSimulator()
        out = sim.simulate(grid, cfg, n_trials=300)
        self.assertLess(out["doubly_stochastic_max_row_err"], 1e-6)
        self.assertLess(out["doubly_stochastic_max_col_err"], 1e-6)
        self.assertEqual(out["drivers"][0]["driver_id"], "D4_FAST")
        self.assertEqual(out["calibration_status"], "UNVALIDATED_ILLUSTRATIVE_ASSUMPTIONS")
        bench = sim.benchmark_vs_static_baseline(grid, cfg, np.array([2, 3, 1, 0, 4, 5]), n_trials=250)
        self.assertTrue(bench["beats_static_baseline"])

    def test_02_kalman_state_space_tyre_beats_persistence_and_ols_and_conformal_calibrates_pi90(self):
        rng = np.random.default_rng(77)
        stints = []
        for _ in range(50):
            laps = np.arange(1, 27, dtype=float)
            cliff_lap = int(rng.integers(14, 19))
            times = [91.5 + (0.045 * l if l <= cliff_lap else 0.045 * cliff_lap + 0.24 * (l - cliff_lap)) + (57 - l) * 0.032 + float(rng.normal(0.0, 0.14)) for l in laps]
            stints.append({"lap_numbers": laps, "lap_times_s": np.array(times)})
        cal_stints, test_stints = stints[:25], stints[25:]

        # 1. Uncalibrated default honestly flags OVERCONSERVATIVE_OUTSIDE_84_95_BAND!
        fc_raw = StateSpaceTyreCliffForecaster()
        b_raw = fc_raw.benchmark_stint_forecasting_vs_baselines(test_stints, total_laps=57)
        self.assertTrue(b_raw["beats_persistence"])
        self.assertTrue(b_raw["beats_expanding_ols"])
        self.assertFalse(b_raw["meets_pi90_acceptance_band"])
        self.assertEqual(b_raw["pi90_calibration_status"], "OVERCONSERVATIVE_OUTSIDE_84_95_BAND")

        # 2. Split-conformal calibrated on disjoint cal_stints lands cleanly inside [0.84, 0.95] on test_stints!
        fc_cal = StateSpaceTyreCliffForecaster()
        fc_cal.fit_conformal_calibration(cal_stints, total_laps=57, alpha=0.10)
        b_cal = fc_cal.benchmark_stint_forecasting_vs_baselines(test_stints, total_laps=57)
        self.assertTrue(b_cal["meets_pi90_acceptance_band"], f"Expected conformal PI90 inside [0.84,0.95], got {b_cal}")

    def test_03_opponent_strategy_inference_beats_median_window_baseline(self):
        rng = np.random.default_rng(88)
        rows = []
        for _ in range(1200):
            comp = int(rng.choice([1, 2, 3])); med = {1: 30, 2: 20, 3: 14}[comp]
            age = int(rng.integers(1, med + 10)); drop = max(0.0, 0.05 * max(0, age - (med - 6)) + float(rng.normal(0.0, 0.18)))
            gb, ga, sc, rem, iw = float(rng.uniform(0.5, 6.0)), float(rng.uniform(0.5, 6.0)), int(rng.random() < 0.05), int(rng.integers(3, 45)), int(abs(age - med) <= 4)
            logit = -4.2 + 0.14 * (age - med) + 1.8 * drop + 2.4 * sc * iw - 0.35 * (gb < 1.8) + 1.4 * iw
            rows.append({"tyre_age": age, "compound_softness": comp, "recent_pace_dropoff_s": drop, "gap_to_car_behind_s": gb, "gap_to_car_ahead_s": ga, "sc_or_vsc_active": sc, "laps_remaining": rem, "in_typical_pit_window": iw, "pitted_this_lap": int(rng.random() < (1.0 / (1.0 + math.exp(-logit))))})
        df = pd.DataFrame(rows)
        eng = OpponentStrategyInferenceEngine(); eng.fit(df.iloc[:850])
        bench = eng.benchmark_vs_median_window_baseline(df.iloc[850:])
        self.assertTrue(bench["beats_baseline"])
        inf = eng.infer_pit_window(19, 57, 19, 2, 0.95, 1.4, 3.5, 0)
        self.assertGreater(inf["prob_rival_pits_within_2_laps"], 0.20)
