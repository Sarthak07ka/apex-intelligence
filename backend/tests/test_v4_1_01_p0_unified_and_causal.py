"""V4.1 P0 Audit Tests: Attacker Skill, Genuine Ensemble / Fail-Closed Abstention, Deep Causal Scans, M1 vs M2, Dependency Audit."""
from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.contracts import CausalBoundaryViolation, ForecastContext, InferenceMode, enforce_deep_causal_boundary
from apex.research_v4.driver_behaviour import HierarchicalDriverBehaviourModel
from apex.research_v4.explainability_uncertainty import ExplainabilityAndUncertaintyEngine
from apex.research_v4.multi_horizon_overtake import CoherentMultiHorizonOvertakeModel
from apex.research_v4.opponent_strategy import OpponentStrategyInferenceEngine
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
from apex.research_v4.unified_framework import UnifiedApexPredictor
from test_v4_01_multi_horizon_and_defensive_competing_risk import _synth_competing_defence_df, _synth_multi_horizon_df
from test_v4_02_driver_behaviour_model import _synth_driver_behaviour_df


class TestV41P0UnifiedAndCausal(unittest.TestCase):
    def _build_stack(self, n_boot_ensemble: int = 12):
        cr_df = _synth_competing_defence_df(440)
        cr_mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=n_boot_ensemble)
        cr_mdl.fit(cr_df, race_col="race_id")

        drv_df, _, _ = _synth_driver_behaviour_df(600)
        drv_mdl = HierarchicalDriverBehaviourModel(fit_empirical_bayes=True)
        drv_mdl.fit(drv_df)

        m1_df = _synth_multi_horizon_df(350)
        m1_mdl = CoherentMultiHorizonOvertakeModel(); m1_mdl.fit(m1_df)

        rng = np.random.default_rng(14)
        opp_rows = []
        for _ in range(400):
            age = int(rng.integers(1, 28)); comp = 2; drop = max(0.0, 0.06 * max(0, age - 12))
            gb, ga, sc, rem, iw = float(rng.uniform(0.5, 5.0)), float(rng.uniform(0.5, 5.0)), int(rng.random() < 0.05), int(rng.integers(5, 40)), int(abs(age - 20) <= 4)
            p = 1.0 / (1.0 + math.exp(-(-3.8 + 0.15 * (age - 20) + 1.5 * drop + 1.2 * iw)))
            opp_rows.append({"tyre_age": age, "compound_softness": comp, "recent_pace_dropoff_s": drop, "gap_to_car_behind_s": gb, "gap_to_car_ahead_s": ga, "sc_or_vsc_active": sc, "laps_remaining": rem, "in_typical_pit_window": iw, "pitted_this_lap": int(rng.random() < p)})
        opp_mdl = OpponentStrategyInferenceEngine(); opp_mdl.fit(pd.DataFrame(opp_rows))

        exp_eng = ExplainabilityAndUncertaintyEngine(list(DefensiveCompetingRiskModel.DEFAULT_FEATURES))
        exp_eng.fit_reference_distribution(cr_df[list(DefensiveCompetingRiskModel.DEFAULT_FEATURES)].values)
        return UnifiedApexPredictor(StateSpaceTyreCliffForecaster(), opp_mdl, cr_mdl, drv_mdl, exp_eng, standalone_m1_engine=m1_mdl), m1_df.iloc[0].to_dict()

    def test_01_attacker_skill_changes_unified_prediction_in_expected_direction(self):
        """P0 #1: All else equal, stronger attacker skill MUST increase pass CIF & lower defender retention."""
        unified, m1_row = self._build_stack(n_boot_ensemble=10)
        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=1850.0, season=2026, circuit_id="BAH")
        laps = np.arange(1, 16, dtype=float)
        times = 92.0 + 0.05 * laps
        stint_ts = np.linspace(500.0, 1840.0, len(laps))
        base_feats = {"observation_ts_s": 1845.0, "gap_s": 0.65, "closing_rate_mps": 1.1, "tyre_age_delta": 4.0, "defender_tyre_age": 15.0, "overtaking_aid_eligible": 1.0, "use_driver_engine_skills": False, "defender_skill_index": 0.0}

        b_weak = unified.predict_coherent_battle_and_race(ctx, "DRV_X", "DRV_Y", laps, times, {**base_feats, "attacker_skill_index": -1.2}, 15, 57, 15, 2, 0.65, 4.0, stint_observation_ts_s=stint_ts)
        b_strong = unified.predict_coherent_battle_and_race(ctx, "DRV_X", "DRV_Y", laps, times, {**base_feats, "attacker_skill_index": +1.4}, 15, 57, 15, 2, 0.65, 4.0, stint_observation_ts_s=stint_ts, m1_standalone_features=m1_row)

        self.assertGreater(b_strong["multi_horizon_overtaking"]["next_3_laps"], b_weak["multi_horizon_overtaking"]["next_3_laps"] + 0.15)
        self.assertLess(b_strong["competing_risk_encounter"]["defensive_retention_marginal"][-1], b_weak["competing_risk_encounter"]["defensive_retention_marginal"][-1] - 0.15)
        # P0 #4: M1 vs M2 explicitly distinguished & M1 diagnostic reported separately
        self.assertEqual(b_strong["multi_horizon_overtaking"]["source_model"], "M2_COMPETING_RISK_SURVIVAL_WITH_M6_PIT_GRAFT")
        self.assertIsNotNone(b_strong["standalone_m1_diagnostic"])
        self.assertIn("max_abs_discrepancy", b_strong["standalone_m1_diagnostic"])

    def test_02_fail_closed_abstention_when_genuine_ensemble_is_unavailable(self):
        """P0 #2: With n_boot_ensemble=0, unified predictor MUST NOT invent ±0.03 offsets; must report unavailable & abstain!"""
        unified, _ = self._build_stack(n_boot_ensemble=0)
        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=1850.0, season=2026, circuit_id="BAH")
        laps = np.arange(1, 16, dtype=float); times = 92.0 + 0.05 * laps; stint_ts = np.linspace(500.0, 1840.0, len(laps))
        feats = {"observation_ts_s": 1845.0, "gap_s": 0.65, "closing_rate_mps": 1.1, "tyre_age_delta": 4.0, "defender_tyre_age": 15.0, "overtaking_aid_eligible": 1.0}
        b = unified.predict_coherent_battle_and_race(ctx, "DRV_01", "DRV_04", laps, times, feats, 15, 57, 15, 2, 0.65, 4.0, stint_observation_ts_s=stint_ts)
        self.assertTrue(b["abstention_gate"]["abstained"])
        self.assertFalse(b["abstention_gate"]["uncertainty"]["epistemic_uncertainty_available"])
        self.assertIsNone(b["abstention_gate"]["uncertainty"]["epistemic_sd"])
        self.assertIn("GENUINE_EPISTEMIC_UNCERTAINTY_UNAVAILABLE", b["abstention_gate"]["reasons"])

    def test_03_adversarial_deep_causal_checks_nested_dicts_arrays_metadata_and_missing_timestamps(self):
        """P0 #3 + Adversarial: future telemetry hidden inside nested dicts/arrays, metadata, stint laps, or missing timestamps."""
        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=1000.0, season=2026, circuit_id="SPA")

        # 1. Missing timestamps -> fail closed!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"gap_s": 0.6}, ctx, require_timestamps=True)

        # 2. Future timestamp hidden inside nested dictionary -> blocked!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0, "nested": {"telemetry": {"sample_ts_s": 1002.5}}}, ctx)

        # 3. Future timestamp hidden inside array inside list -> blocked!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0, "packets": [{"timestamps_s": np.array([980.0, 995.0, 1001.0])}]}, ctx)

        # 4. Forbidden key hidden inside ctx.metadata -> blocked!
        ctx_bad_meta = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, 1000.0, 2026, "SPA", metadata={"debug": {"actual_cliff_lap": 28}})
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0}, ctx_bad_meta)

        # 5. Stint array missing stint_observation_ts_s -> blocked!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0}, ctx, stint_laps=np.array([1, 2, 3]), stint_times_s=np.array([92.0, 92.1, 92.2]), stint_observation_ts_s=None, current_lap=3)

        # 6. Stint lap number exceeding current_lap -> blocked!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0}, ctx, stint_laps=np.array([1, 2, 4]), stint_times_s=np.array([92.0, 92.1, 92.2]), stint_observation_ts_s=np.array([90.0, 182.0, 274.0]), current_lap=3)

        # 7. Future timestamp inside stint_observation_ts_s -> blocked!
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary({"observation_ts_s": 995.0}, ctx, stint_laps=np.array([1, 2, 3]), stint_times_s=np.array([92.0, 92.1, 92.2]), stint_observation_ts_s=np.array([90.0, 182.0, 1005.0]), current_lap=3)

    def test_04_unseen_drivers_and_constructors_handled_gracefully(self):
        """Adversarial: unseen rookie driver & unseen constructor shrink cleanly to prior with wider SE."""
        unified, _ = self._build_stack(n_boot_ensemble=10)
        unseen_prof = unified.drivers.get_driver_profile("ROOKIE_2027_NEW")
        self.assertTrue(unseen_prof["is_unseen_driver"])
        self.assertEqual(unseen_prof["attacking_log_odds"], 0.0)
        self.assertGreater(unseen_prof["attacking_se"], 0.1)

        # Predict on DataFrame containing unseen constructor & unseen drivers -> no crash!
        df_unseen = pd.DataFrame([{
            "attacker_id": "ROOKIE_A", "defender_id": "ROOKIE_B",
            "attacker_constructor": "CADILLAC_2026", "defender_constructor": "AUDI_2026",
            "circuit_id": "MADRID_2026", "gap_s": 0.7, "tyre_age_delta": 5.0,
            "relative_car_pace_s": -0.2, "overtaking_aid_eligible": 1.0,
        }])
        probs = unified.drivers.predict_proba(df_unseen)
        self.assertTrue(0.0 < float(probs[0]) < 1.0)

    def test_05_dependency_audit_pit_grafting_does_not_multiply_pit_probs_and_reports_iia_approximation(self):
        """P0 #5: Verify pit hazard is grafted (replaced), NOT multiplied, and dependency_audit discloses shared tyre_age."""
        unified, _ = self._build_stack(n_boot_ensemble=10)
        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=1850.0, season=2026, circuit_id="BAH")
        laps = np.arange(1, 20, dtype=float); times = 91.5 + 0.05 * laps; stint_ts = np.linspace(500.0, 1840.0, len(laps))
        feats = {"observation_ts_s": 1845.0, "gap_s": 0.65, "closing_rate_mps": 1.1, "tyre_age_delta": 6.0, "defender_tyre_age": 19.0, "overtaking_aid_eligible": 1.0}
        b = unified.predict_coherent_battle_and_race(ctx, "DRV_01", "DRV_04", laps, times, feats, 19, 57, 19, 2, 0.65, 4.0, stint_observation_ts_s=stint_ts)
        # Step-1 PIT_STOP_ABORT equals M6 step-1 hazard exactly (replaced, not multiplied!)
        self.assertAlmostEqual(b["competing_risk_encounter"]["cumulative_incidence"]["PIT_STOP_ABORT"][0], b["opponent_strategy"]["step_hazards"][0], places=5)
        self.assertEqual(b["competing_risk_encounter"]["pit_override_method"], "PROPORTIONAL_SIMPLEX_IIA_GRAFTING_APPROXIMATION")
        self.assertFalse(b["dependency_audit"]["exact_joint_causal_factorization_claimed"])
        self.assertIn("defender_tyre_age", b["dependency_audit"]["shared_upstream_covariates"])
