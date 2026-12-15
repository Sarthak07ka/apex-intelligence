from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.validation.adversarial_suite import AdversarialScientificAuditor
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.schemas import DataProvenance, DefectSeverity, ModelFamily, PromotionState
from apex.validation.synthetic_fixtures import (
    build_12_defect_injection_scenarios, make_clean_opponent_pit_stop,
)


class TestVal02AdversarialDefectsAndCalibration(unittest.TestCase):
    def test_01_all_12_deliberately_injected_defects_detected(self):
        scenarios = build_12_defect_injection_scenarios()
        self.assertEqual(len(scenarios), 12)
        for sc in scenarios:
            rep = validate_model_predictions(
                sc["family"], sc["df"], sc["name"].lower(), "1.0",
                provenance=DataProvenance.SYNTHETIC_DEFECT_INJECTION.value,
                metadata=sc["metadata"],
            )
            cats = {d["category"] for d in rep.defects}
            self.assertIn(sc["expected_defect_category"], cats, f"{sc['name']} missed {sc['expected_defect_category']}; got {cats}")
            self.assertNotEqual(rep.recommended_state, PromotionState.OPERATIONALLY_VALIDATED.value)
            if sc["name"] == "DEFECT_07_MISLEADING_INTERVALS":
                # Severe 35% coverage on n=300/10 races must escalate to CRITICAL -> FAILED_VALIDATION!
                self.assertEqual(rep.recommended_state, PromotionState.FAILED_VALIDATION.value)

    def test_02_adv10a_multi_seed_stationary_null_fpr_vs_true_deterioration_power(self):
        """Review Finding #2: Test ADV-10A false-positive rate across 15 deterministic seeds under
        stationary null AND detection power when true post-2026 deterioration is injected!"""
        aud = AdversarialScientificAuditor()
        fp_count = 0
        tp_count = 0
        n_seeds = 15
        for s in range(n_seeds):
            df = make_clean_opponent_pit_stop(n_races=12, rows_per_race=32, seed=500 + s)
            y = df["y_pitted"].values.astype(float)
            yp = df["p_pit"].values.astype(float)
            yb = df["base_p_pit"].values.astype(float)
            # Stationary null (no era shift) -> ADV-10A should rarely fire!
            null_defects = aud.check_regulation_era_deterioration(df, (yp - y) ** 2, (yb - y) ** 2, era_boundary_season=2026, max_skill_drop=0.10, seed=100 + s)
            if any(d.defect_id == "ADV-10A" for d in null_defects):
                fp_count += 1

            # True post-2026 deterioration (degrade post-2026 predictions toward noisy/inverted)
            post = df["season"].values >= 2026
            yp_deg = yp.copy()
            yp_deg[post] = np.clip(0.35 - 0.30 * yp[post], 0.02, 0.90)
            det_defects = aud.check_regulation_era_deterioration(df, (yp_deg - y) ** 2, (yb - y) ** 2, era_boundary_season=2026, max_skill_drop=0.10, seed=100 + s)
            if any(d.defect_id == "ADV-10A" for d in det_defects):
                tp_count += 1

        fpr = fp_count / n_seeds
        power = tp_count / n_seeds
        self.assertLessEqual(fpr, 0.15, f"ADV-10A null FPR too high: {fp_count}/{n_seeds} ({fpr:.2f})")
        self.assertGreaterEqual(power, 0.85, f"ADV-10A detection power too low: {tp_count}/{n_seeds} ({power:.2f})")

    def test_03_adv07c_interval_coverage_severity_respects_sample_size_and_uncertainty(self):
        """Review Finding #3: Point estimate 0.80 on tiny n=25 has wide CI overlapping [0.84, 0.95] -> NO false alarm;
        exact same 0.80 on large n=300 across 10 races has CI strictly below 0.84 -> HIGH;
        0.65 on n=300 across 10 races has CI strictly below 0.78 -> CRITICAL!"""
        aud = AdversarialScientificAuditor()

        # Small n=25, 20/25 = 0.80 -> Wilson 95% CI is [0.61, 0.91] which overlaps [0.84, 0.95] -> 0 defects!
        hits_small = np.array([1] * 20 + [0] * 5, dtype=float)
        d_small, info_s = aud.check_misleading_confidence_intervals(pi90_hits=hits_small, race_ids=np.repeat(["R1", "R2", "R3", "R4", "R5"], 5))
        self.assertEqual(d_small, [], f"Small-n coverage overlapping band should not trigger defect: {d_small}")

        # Large n=500, 400/500 = 0.80 across 10 races -> exact Wilson/cluster 95% CI [0.763, 0.833] strictly < 0.84 -> HIGH!
        hits_mod = np.tile([1, 1, 1, 1, 0], 100).astype(float)
        races_10_500 = np.repeat([f"R{i}" for i in range(10)], 50)
        d_mod, _ = aud.check_misleading_confidence_intervals(pi90_hits=hits_mod, race_ids=races_10_500)
        races_10 = np.repeat([f"R{i}" for i in range(10)], 30)
        self.assertEqual(len(d_mod), 1)
        self.assertEqual(d_mod[0].severity, DefectSeverity.HIGH)

        # Severe n=300, 180/300 = 0.60 across 10 races -> 95% CI strictly below 0.78 -> CRITICAL!
        hits_sev = np.tile([1, 1, 1, 0, 0], 60).astype(float)
        d_sev, _ = aud.check_misleading_confidence_intervals(pi90_hits=hits_sev, race_ids=races_10)
        self.assertEqual(len(d_sev), 1)
        self.assertEqual(d_sev[0].severity, DefectSeverity.CRITICAL)
