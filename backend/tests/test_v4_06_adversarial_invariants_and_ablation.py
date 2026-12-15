from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.contracts import CausalBoundaryViolation, ForecastContext, InferenceMode, enforce_deep_causal_boundary
from apex.research_v4.explainability_uncertainty import ExplainabilityAndUncertaintyEngine
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
from test_v4_01_multi_horizon_and_defensive_competing_risk import _synth_competing_defence_df


class TestV4AdversarialInvariantsAndAblation(unittest.TestCase):
    def test_01_tyre_cliff_hazard_model_and_monotone_variance_growth(self):
        rng = np.random.default_rng(123)
        rows = []
        for _ in range(400):
            comp = int(rng.choice([1, 2, 3])); age = int(rng.integers(2, 34))
            slope = float(rng.uniform(0.02, 0.25)); accel = float(rng.uniform(-0.02, 0.08)); temp = float(rng.uniform(22.0, 48.0))
            logit = -4.0 + 0.12 * age + 10.0 * slope + 22.0 * accel + 0.03 * (temp - 30.0) + 0.5 * comp
            rows.append({"tyre_age": age, "filtered_deg_slope": slope, "slope_acceleration": accel, "track_temp_c": temp, "compound_softness": comp, "cliff_within_3_laps": int(rng.random() < (1.0 / (1.0 + math.exp(-logit))))})
        df = pd.DataFrame(rows)
        fc = StateSpaceTyreCliffForecaster(); fc.fit_cliff_hazard_model(df.iloc[:300])
        self.assertGreater(fc.predict_cliff_prob(24, 0.20, 0.05, 42.0, 3), fc.predict_cliff_prob(4, 0.03, 0.0, 30.0, 1) + 0.40)

        laps = np.arange(1, 12, dtype=float)
        filt = fc.filter_stint(laps, 92.0 + 0.05 * laps + (57 - laps) * 0.032, total_laps=57)
        fut = fc.forecast_future_laps(filt, last_lap_number=11, total_laps=57, horizon_laps=8)
        sds = [r["pred_sd_s"] for r in fut]
        self.assertTrue(all(sds[i] < sds[i + 1] for i in range(len(sds) - 1)))

    def test_02_high_dimensional_d12_antithetic_shapley_obeys_efficiency_axiom(self):
        rng = np.random.default_rng(7)
        X_bg = rng.normal(0.0, 1.0, size=(60, 12)); w = rng.normal(0.0, 0.5, size=12)
        exp = ExplainabilityAndUncertaintyEngine([f"f{i}" for i in range(12)])
        exp.fit_reference_distribution(X_bg, max_bg_rows=40)
        sh = exp.compute_exact_shapley(lambda M: 1.0 / (1.0 + np.exp(-(M @ w))), rng.normal(0.0, 1.0, size=12))
        self.assertLess(sh["efficiency_axiom_error"], 1e-9)

    def test_03_causal_live_vs_historical_reconstruction_mode_separation(self):
        retro_payload = {"gap_s": 0.5, "final_position": 2, "feature_computed_at_ts": 9999.0}
        ctx_live = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=500.0, season=2026, circuit_id="MON")
        ctx_hist = ForecastContext(InferenceMode.HISTORICAL_RECONSTRUCTION, forecast_ts_s=500.0, season=2026, circuit_id="MON")
        with self.assertRaises(CausalBoundaryViolation):
            enforce_deep_causal_boundary(retro_payload, ctx_live)
        enforce_deep_causal_boundary(retro_payload, ctx_hist)

    def test_04_pit_override_reduces_pass_probability_proportionally_without_simplex_violation(self):
        df = _synth_competing_defence_df(320)
        mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=0); mdl.fit(df)
        sample = df.iloc[10].to_dict()
        low_pit = mdl.predict_outcomes(sample, external_pit_hazard_override=[0.02, 0.02, 0.02, 0.02])
        high_pit = mdl.predict_outcomes(sample, external_pit_hazard_override=[0.65, 0.50, 0.40, 0.30])
        self.assertLess(low_pit["max_simplex_conservation_error"], 1e-6)
        self.assertLess(high_pit["max_simplex_conservation_error"], 1e-6)
        self.assertGreater(high_pit["cumulative_incidence"]["PIT_STOP_ABORT"][-1], low_pit["cumulative_incidence"]["PIT_STOP_ABORT"][-1])
        self.assertLess(high_pit["cumulative_incidence"]["PASS_CONVERTED"][-1], low_pit["cumulative_incidence"]["PASS_CONVERTED"][-1])
