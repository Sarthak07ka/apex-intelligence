from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.contracts import CausalBoundaryViolation, ForecastContext, InferenceMode
from apex.research_v4.driver_behaviour import HierarchicalDriverBehaviourModel
from apex.research_v4.explainability_uncertainty import ExplainabilityAndUncertaintyEngine
from apex.research_v4.opponent_strategy import OpponentStrategyInferenceEngine
from apex.research_v4.race_outcome_sim import DriverRaceState
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
from apex.research_v4.unified_framework import UnifiedApexPredictor
from test_v4_01_multi_horizon_and_defensive_competing_risk import _synth_competing_defence_df
from test_v4_02_driver_behaviour_model import _synth_driver_behaviour_df


class TestV4UnifiedProbabilisticFramework(unittest.TestCase):
    def test_01_unified_framework_enforces_coherence_genuine_ensemble_and_causal_timestamps(self):
        cr_df = _synth_competing_defence_df(400)
        cr_mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=12)
        cr_mdl.fit(cr_df, race_col="race_id")

        drv_df, _, _ = _synth_driver_behaviour_df(500)
        drv_mdl = HierarchicalDriverBehaviourModel(); drv_mdl.fit(drv_df)

        rng = np.random.default_rng(14)
        opp_rows = []
        for _ in range(500):
            age = int(rng.integers(1, 28)); comp = 2; drop = max(0.0, 0.06 * max(0, age - 12))
            gb, ga, sc, rem, iw = float(rng.uniform(0.5, 5.0)), float(rng.uniform(0.5, 5.0)), int(rng.random() < 0.05), int(rng.integers(5, 40)), int(abs(age - 20) <= 4)
            p = 1.0 / (1.0 + math.exp(-(-3.8 + 0.15 * (age - 20) + 1.5 * drop + 1.2 * iw)))
            opp_rows.append({"tyre_age": age, "compound_softness": comp, "recent_pace_dropoff_s": drop, "gap_to_car_behind_s": gb, "gap_to_car_ahead_s": ga, "sc_or_vsc_active": sc, "laps_remaining": rem, "in_typical_pit_window": iw, "pitted_this_lap": int(rng.random() < p)})
        opp_mdl = OpponentStrategyInferenceEngine(); opp_mdl.fit(pd.DataFrame(opp_rows))

        exp_eng = ExplainabilityAndUncertaintyEngine(list(DefensiveCompetingRiskModel.DEFAULT_FEATURES))
        exp_eng.fit_reference_distribution(cr_df[list(DefensiveCompetingRiskModel.DEFAULT_FEATURES)].values)

        unified = UnifiedApexPredictor(
            tyre_engine=StateSpaceTyreCliffForecaster(),
            opponent_engine=opp_mdl,
            encounter_engine=cr_mdl,
            driver_engine=drv_mdl,
            explain_engine=exp_eng,
        )

        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=1850.0, season=2026, circuit_id="BAH", data_completeness=0.98)
        laps = np.arange(1, 20, dtype=float)
        times = 91.5 + 0.05 * laps + (57 - laps) * 0.032 + np.where(laps > 16, 0.22 * (laps - 16), 0.0)
        stint_ts = np.cumsum(times)
        stint_ts = stint_ts - (stint_ts[-1] - 1848.0)  # All lap timestamps <= 1850.0!
        enc_feats = {"observation_ts_s": 1849.5, "gap_s": 0.62, "closing_rate_mps": 1.35, "tyre_age_delta": 8.0, "defender_tyre_age": 19.0, "overtaking_aid_eligible": 1.0}
        grid = [
            DriverRaceState("DRV_04", 1, 0.0, 91.8, "MEDIUM", 19, (22,), ("HARD",)),
            DriverRaceState("DRV_01", 2, 0.62, 91.5, "MEDIUM", 11, (28,), ("HARD",)),
            DriverRaceState("DRV_02", 3, 4.2, 92.0, "HARD", 14, (35,), ("MEDIUM",)),
            DriverRaceState("DRV_03", 4, 9.5, 92.3, "HARD", 14, (36,), ("MEDIUM",)),
        ]
        bundle = unified.predict_coherent_battle_and_race(
            ctx, "DRV_01", "DRV_04", laps, times, enc_feats,
            current_lap=19, total_laps=57, defender_tyre_age=19, defender_compound_softness=2,
            gap_behind_defender_s=0.62, gap_ahead_of_defender_s=5.0,
            stint_observation_ts_s=stint_ts, grid_states=grid, n_sim_trials=200,
        )
        self.assertTrue(bundle["coherence_audit"]["all_invariants_satisfied"])
        self.assertTrue(bundle["abstention_gate"]["uncertainty"]["epistemic_uncertainty_available"])
        self.assertFalse(bundle["dependency_audit"]["exact_joint_causal_factorization_claimed"])
        self.assertNotEqual(bundle["dependency_audit"]["injected_driver_skills"]["attacker_skill_index"], 0.0)

        with self.assertRaises(CausalBoundaryViolation):
            unified.predict_coherent_battle_and_race(
                ctx, "DRV_01", "DRV_04", laps, times, {**enc_feats, "final_position": 1},
                current_lap=19, total_laps=57, defender_tyre_age=19, defender_compound_softness=2,
                gap_behind_defender_s=0.62, gap_ahead_of_defender_s=5.0, stint_observation_ts_s=stint_ts,
            )
