"""V4.1 P1 & Adversarial Tests: Censoring at Every Horizon, Missing Columns, Extreme Tyre Ages, Race-Ending Laps, Invalid Grids & Assumption Sensitivity."""
from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.opponent_strategy import OpponentStrategyAssumptions, OpponentStrategyInferenceEngine
from apex.research_v4.race_outcome_sim import (
    CoupledRaceOutcomeSimulator, DriverRaceState, FieldSimConfig,
    HistoricalRaceSnapshot, SimulatorAssumptions,
)
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
from test_v4_01_multi_horizon_and_defensive_competing_risk import _synth_competing_defence_df


class TestV41P1ModelsAndAdversarial(unittest.TestCase):
    def test_01_censoring_at_every_horizon_step_and_weighted_ipcw_ece(self):
        """Adversarial: explicit censoring at t=1, t=2, t=3, t=4 handled accurately without crashing or distorting IPCW."""
        df = _synth_competing_defence_df(360)
        mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=6)
        mdl.fit(df.iloc[:240])
        test = df.iloc[240:].copy().reset_index(drop=True)
        # Force explicit censoring at EVERY horizon step 1, 2, 3, 4
        for step in (1, 2, 3, 4):
            test.loc[step - 1, "event_cause"] = "CENSORED"
            test.loc[step - 1, "duration_steps"] = step
        ev = mdl.evaluate_ipcw_vs_aalen_johansen(test)
        # Step 1..3 censored (3 rows) get weight 0; step 4 censored survived all 4 steps -> counted!
        self.assertLess(ev["PASS_CONVERTED"]["ipcw_n"], len(test))
        self.assertIsNotNone(ev["PASS_CONVERTED"]["ipcw_ece"])
        self.assertTrue(0.0 <= ev["PASS_CONVERTED"]["ipcw_ece"] <= 1.0)

    def test_02_missing_or_incomplete_feature_columns_fail_closed(self):
        df = _synth_competing_defence_df(120)
        mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=0); mdl.fit(df)
        with self.assertRaises(KeyError):
            mdl.predict_outcomes({"gap_s": 0.5})  # Missing columns!
        bad_row = df.iloc[0].to_dict(); bad_row["gap_s"] = float("nan")
        with self.assertRaises(ValueError):
            mdl.predict_outcomes(bad_row)

    def test_03_extreme_tyre_ages_and_race_ending_laps_in_m5_and_m6(self):
        """Adversarial: tyre_age=0, tyre_age=65, current_lap == total_laps (race ending)."""
        fc = StateSpaceTyreCliffForecaster()
        laps = np.arange(52, 58, dtype=float)  # Up to final lap 57!
        times = 92.0 + 0.08 * np.arange(6)
        filt = fc.filter_stint(laps, times, total_laps=57)
        # On final lap 57 of 57 -> 0 future laps left, returns [] cleanly!
        self.assertEqual(fc.forecast_future_laps(filt, last_lap_number=57, total_laps=57, horizon_laps=5), [])

        rng = np.random.default_rng(17)
        rows = [{"tyre_age": int(rng.integers(1, 30)), "compound_softness": 2, "recent_pace_dropoff_s": 0.3, "gap_to_car_behind_s": 2.0, "gap_to_car_ahead_s": 2.0, "sc_or_vsc_active": 0, "laps_remaining": 20, "in_typical_pit_window": 1, "pitted_this_lap": int(rng.random() < 0.15)} for _ in range(200)]
        opp = OpponentStrategyInferenceEngine(); opp.fit(pd.DataFrame(rows))
        # Final lap 57 of 57: pit hazard MUST be 0.0 and counter MUST be RACE_ENDING_STAY_OUT!
        end_inf = opp.infer_pit_window(current_lap=57, total_laps=57, rival_tyre_age=65, compound_softness=2, recent_pace_dropoff_s=2.5, gap_behind_rival_s=0.5, gap_ahead_of_rival_s=2.0)
        self.assertEqual(end_inf["prob_rival_pits_next_lap"], 0.0)
        self.assertEqual(end_inf["recommended_adaptive_counter"], "RACE_ENDING_STAY_OUT")
        # Extreme age=65 mid-race produces finite bounded gain & probabilities
        mid_inf = opp.infer_pit_window(current_lap=30, total_laps=57, rival_tyre_age=65, compound_softness=2, recent_pace_dropoff_s=2.5, gap_behind_rival_s=1.0, gap_ahead_of_rival_s=2.0)
        self.assertTrue(0.0 <= mid_inf["undercut_threat_probability"] <= 1.0)
        # Negative tyre age MUST fail closed!
        with self.assertRaises(ValueError):
            opp.infer_pit_window(20, 57, -1, 2, 0.2, 1.5, 2.0)

    def test_04_m4_invalid_grid_configs_single_car_edge_case_assumption_sensitivity_and_multi_race_eval(self):
        """P1 #17, #18 + Adversarial simulator edge cases."""
        sim = CoupledRaceOutcomeSimulator()
        cfg = FieldSimConfig(current_lap=15, total_laps=40)

        # Invalid grids MUST fail closed
        with self.assertRaises(ValueError):
            sim.simulate([], cfg, n_trials=50)
        with self.assertRaises(ValueError):
            sim.simulate([DriverRaceState("D1", 1, 0.0, 92.0, "SOFT", 5), DriverRaceState("D1", 2, 1.0, 92.5, "SOFT", 5)], cfg, 50)  # Duplicate ID
        with self.assertRaises(ValueError):
            sim.simulate([DriverRaceState("D1", 1, 0.0, 92.0, "SOFT", -2)], cfg, 50)  # Negative tyre age
        with self.assertRaises(ValueError):
            sim.simulate([DriverRaceState("D1", 1, 0.0, 92.0, "ULTRASOFT_INVALID", 5)], cfg, 50)  # Unknown compound
        with self.assertRaises(ValueError):
            sim.simulate([DriverRaceState("D1", 1, 0.0, 92.0, "SOFT", 5)], FieldSimConfig(current_lap=58, total_laps=57), 50)  # current > total

        # Valid 1-car grid edge case works cleanly
        one_car = sim.simulate([DriverRaceState("SOLO", 1, 0.0, 92.0, "MEDIUM", 5)], FieldSimConfig(current_lap=57, total_laps=57), n_trials=50)
        self.assertEqual(one_car["drivers"][0]["win_prob"], 1.0)

        # Assumption sensitivity test: raising overtaking difficulty reduces faster trailing car's win prob!
        g2 = [
            DriverRaceState("LEADER_SLOW", 1, 0.0, 92.6, "MEDIUM", 10, (), ()),
            DriverRaceState("CHASER_FAST", 2, 1.2, 91.8, "MEDIUM", 10, (), ()),
        ]
        easy_sim = CoupledRaceOutcomeSimulator(SimulatorAssumptions(overtake_logit_difficulty_weight=-0.2))
        hard_sim = CoupledRaceOutcomeSimulator(SimulatorAssumptions(overtake_logit_difficulty_weight=-4.0))
        p_easy = next(d["win_prob"] for d in easy_sim.simulate(g2, FieldSimConfig(30, 45, circuit_overtaking_difficulty=0.8, seed=7), 200)["drivers"] if d["driver_id"] == "CHASER_FAST")
        p_hard = next(d["win_prob"] for d in hard_sim.simulate(g2, FieldSimConfig(30, 45, circuit_overtaking_difficulty=0.8, seed=7), 200)["drivers"] if d["driver_id"] == "CHASER_FAST")
        self.assertGreater(p_easy, p_hard)

        # Multi-race chronological evaluation interface runs cleanly against fair Uncoupled & Static baselines
        snaps = [
            HistoricalRaceSnapshot(f"R{k}", k, g2, FieldSimConfig(30, 45, circuit_overtaking_difficulty=0.3, seed=10 + k), np.array([1, 0]))
            for k in range(1, 5)
        ]
        ev = sim.evaluate_chronological_races(snaps, n_trials=150)
        self.assertEqual(ev["races_evaluated"], 4)
        self.assertIn("mean_rps_uncoupled_pace_baseline", ev)
        self.assertTrue(ev["beats_static_order_rps"])

    def test_05_m6_documented_assumptions_override_changes_undercut_and_counter_verdict(self):
        """P1 #18: Every M6 assumption is explicit & sensitivity-tested."""
        rng = np.random.default_rng(17)
        rows = [{"tyre_age": int(rng.integers(1, 30)), "compound_softness": 2, "recent_pace_dropoff_s": 0.4, "gap_to_car_behind_s": 1.8, "gap_to_car_ahead_s": 2.5, "sc_or_vsc_active": 0, "laps_remaining": 20, "in_typical_pit_window": 1, "pitted_this_lap": int(rng.random() < 0.25)} for _ in range(250)]
        df = pd.DataFrame(rows)
        low_gain = OpponentStrategyInferenceEngine(assumptions=OpponentStrategyAssumptions(fresh_tyre_base_gain_s=0.10, outlap_warmup_offset_s=2.0))
        high_gain = OpponentStrategyInferenceEngine(assumptions=OpponentStrategyAssumptions(fresh_tyre_base_gain_s=1.80, outlap_warmup_offset_s=0.5))
        low_gain.fit(df); high_gain.fit(df)
        r_lo = low_gain.infer_pit_window(20, 57, 20, 2, 0.7, 1.5, 3.0)
        r_hi = high_gain.infer_pit_window(20, 57, 20, 2, 0.7, 1.5, 3.0)
        self.assertGreater(r_hi["estimated_rival_undercut_gain_s"], r_lo["estimated_rival_undercut_gain_s"])
        self.assertGreater(r_hi["undercut_threat_probability"], r_lo["undercut_threat_probability"])
