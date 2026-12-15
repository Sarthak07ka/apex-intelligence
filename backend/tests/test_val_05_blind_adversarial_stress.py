"""Independent Blind Adversarial Stress Tests (Review Finding #5).

Scenarios designed independently of the original 12 synthetic defect fixtures to challenge
the auditor against subtle, non-obvious scientific failure modes:
  1. Race-mean target encoding leakage (moderate row-level corr ~0.45, exact race-mean leakage!)
  2. Heavy-tailed Student-t lap-time outliers breaking Gaussian PI90 while MAE still beats baseline
  3. Subtle Cox calibration slope distortion (underconfident compressed probabilities with low Brier!)
  4. Nonlinear quadratic proxy missed by linear Pearson correlation (|r| ~ 0, stump AUC ~ 1.0)
  5. Red-flag shortened race distance leakage hidden in only 1 of 10 races
  6. Competing-risk simplex drift summing to 1.05 across causes
"""
from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.validation.adversarial_suite import AdversarialScientificAuditor
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.schemas import DataProvenance, ModelFamily, PromotionState
from apex.validation.synthetic_fixtures import (
    make_clean_competing_risks, make_clean_next_lap_time, make_clean_overtaking_multi_horizon,
)


class TestVal05BlindAdversarialStress(unittest.TestCase):
    def test_01_subtle_race_mean_target_encoding_leakage_caught(self):
        """A feature equal to the future race-average overtake rate has only moderate row-level r (~0.3-0.5),
        bypassing simple row-level correlation thresholds, but ADV-01H catches it via race-level audit!"""
        df = make_clean_overtaking_multi_horizon(n_races=10, rows_per_race=24, seed=701)
        df["sneaky_race_encoding"] = df.groupby("race_id")["y_next_3_laps"].transform("mean")
        rep = validate_model_predictions(
            ModelFamily.OVERTAKING_MULTI_HORIZON.value, df, "blind_race_enc", "1.0",
            DataProvenance.SYNTHETIC_DEFECT_INJECTION.value,
            metadata={"feature_cols": ["signal_x", "sneaky_race_encoding"]},
        )
        self.assertEqual(rep.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertTrue(any(d["defect_id"] == "ADV-01H" for d in rep.defects))

    def test_02_heavy_tailed_student_t_lap_outliers_break_gaussian_pi90_despite_good_mae(self):
        """Student-t df=2.1 lap residuals let point MAE beat persistence while breaking nominal Gaussian PI90!"""
        rng = np.random.default_rng(702)
        df = make_clean_next_lap_time(n_races=10, rows_per_race=30, seed=702)
        errs = rng.standard_t(df=2.1, size=len(df)) * 0.14
        df["pred_lap_time_s"] = (df["y_lap_time_s"] - errs).round(4)
        # Naive narrow Gaussian PI assuming sd=0.09 -> heavy tails cause severe undercoverage!
        df["pi90_low_s"] = (df["pred_lap_time_s"] - 0.14).round(4)
        df["pi90_high_s"] = (df["pred_lap_time_s"] + 0.14).round(4)
        df["base_persistence_s"] = (df["y_lap_time_s"] + rng.normal(0.0, 0.35, len(df))).round(4)
        df["base_ols_s"] = (df["y_lap_time_s"] + rng.normal(0.0, 0.40, len(df))).round(4)
        rep = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df, "blind_heavy_tail", "1.0", DataProvenance.SYNTHETIC_DEFECT_INJECTION.value)
        self.assertTrue(any(d["category"] == "misleading_confidence_interval" for d in rep.defects))

    def test_03_compressed_underconfident_probabilities_caught_by_cox_slope(self):
        """Compressing probabilities to [0.42, 0.58] triggers severe Cox calibration slope > 1.55!"""
        rng = np.random.default_rng(703)
        p_true = rng.uniform(0.10, 0.90, size=300)
        y = (rng.random(300) < p_true).astype(float)
        p_compressed = 0.50 + 0.12 * (p_true - 0.50)  # Severe underconfidence -> Cox slope >> 1.55!
        aud = AdversarialScientificAuditor()
        defs = aud.check_probability_calibration(y, p_compressed, max_ece=0.25)
        self.assertTrue(any(d.defect_id == "ADV-08C" for d in defs), f"Expected Cox slope defect ADV-08C, got {defs}")

    def test_04_nonlinear_symmetric_target_proxy_zero_linear_corr_caught_by_stump(self):
        rng = np.random.default_rng(704)
        df = make_clean_overtaking_multi_horizon(n_races=8, rows_per_race=24, seed=704)
        signs = rng.choice([-1.0, 1.0], size=len(df))
        df["sym_proxy"] = np.where(df["y_next_3_laps"] == 1, rng.normal(0.0, 0.04, len(df)), signs * 4.5)
        # Confirm linear correlation is near zero, yet ADV-01G catches it!
        self.assertLess(abs(float(np.corrcoef(df["sym_proxy"], df["y_next_3_laps"])[0, 1])), 0.20)
        aud = AdversarialScientificAuditor()
        defs = aud.check_future_information_leakage(df, feature_cols=["signal_x", "sym_proxy"], target_col="y_next_3_laps")
        self.assertTrue(any(d.defect_id == "ADV-01G" for d in defs))

    def test_05_single_race_red_flag_completed_length_leakage_caught(self):
        df = make_clean_overtaking_multi_horizon(n_races=6, rows_per_race=20, seed=705)
        df["lap_number"] = np.tile(np.arange(1, 21), 6)
        df["scheduled_total_laps"] = 57
        df["actual_completed_laps"] = np.where(df["race_chronological_order"] == 4, 24, 57)
        # Leak actual shortened finish lap 24 into laps_remaining ONLY on Race 4!
        df["laps_remaining"] = df["actual_completed_laps"] - df["lap_number"]
        aud = AdversarialScientificAuditor()
        defs = aud.check_future_information_leakage(df)
        self.assertTrue(any(d.defect_id == "ADV-01D" for d in defs))

    def test_06_competing_risk_simplex_violation_fails_closed(self):
        df = make_clean_competing_risks(n_races=8, rows_per_race=24, seed=706)
        df["cif_pass"] = np.clip(df["cif_pass"] + 0.06, 0.0, 1.0)  # Sum now ~1.06!
        rep = validate_model_predictions(ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value, df, "blind_simplex", "1.0", DataProvenance.SYNTHETIC_DEFECT_INJECTION.value)
        self.assertEqual(rep.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertTrue(any(d["defect_id"] == "INV-M2-SIMPLEX" for d in rep.defects))
