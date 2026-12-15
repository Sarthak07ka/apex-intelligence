from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.science_v5.counterfactual_scm import (
    CounterfactualIntervention, CounterfactualRaceSCMEngine, FactualRaceEvidence,
)


class TestV5ProgrammeBCounterfactualSCM(unittest.TestCase):
    def test_01_crn_reduces_variance_and_partial_identification_brackets_point_estimate(self):
        eng = CounterfactualRaceSCMEngine()
        factual = FactualRaceEvidence(total_laps=57, observed_pit_lap=22, observed_next_compound="HARD", observed_early_deg_rate_s=0.068)
        base = CounterfactualIntervention("Factual_L22_HARD", pit_lap=22, next_compound="HARD")
        alt = CounterfactualIntervention("Undercut_L19_HARD", pit_lap=19, next_compound="HARD", rival_reaction_prob=0.50)

        res = eng.evaluate_counterfactual_contrast(factual, base, alt, rival_reaction_bounds=(0.10, 0.90), n_draws=350, seed=42)
        # Common Random Numbers MUST dramatically reduce contrast variance vs independent draws!
        self.assertGreater(res["crn_variance_reduction_ratio"], 5.0)
        lo, hi = res["partial_identification_bounds_delta_s"]["identified_interval_s"]
        self.assertLessEqual(lo, res["point_contrast_delta_s"] + 0.05)
        self.assertGreaterEqual(hi, res["point_contrast_delta_s"] - 0.05)
        self.assertGreater(hi - lo, 0.3)  # Rival reaction uncertainty genuinely widens bounds!

    def test_02_aipw_recovers_true_causal_effect_when_observational_association_has_wrong_sign(self):
        """Adversarial Simpson-style confounding test:
        High-degradation cars pit early (A=1) and finish slower overall, making naive observational
        comparison say early pitting HURTS race time (+1.2s), even though true causal ATE = -1.5s!"""
        rng = np.random.default_rng(77)
        n = 1200
        deg_rate = rng.normal(0.0, 1.0, n)  # Confounder X: higher deg -> worse race time AND more likely to pit early!
        traffic = rng.normal(0.0, 1.0, n)
        p_treat = 1.0 / (1.0 + np.exp(-(1.6 * deg_rate - 0.5 * traffic)))
        A = (rng.random(n) < p_treat).astype(int)
        # True causal effect of early undercut A=1 is -1.5s (FASTER!), confounded by +3.2*deg_rate!
        Y = 5200.0 - 1.5 * A + 3.2 * deg_rate + 0.8 * traffic + rng.normal(0.0, 0.9, n)
        df = pd.DataFrame({"early_pit": A, "race_time_s": Y, "deg_rate": deg_rate, "traffic": traffic})

        out = CounterfactualRaceSCMEngine().estimate_observational_vs_aipw_causal_effect(df, "early_pit", "race_time_s", ["deg_rate", "traffic"])
        # Naive observational diff has the WRONG SIGN (> 0)!
        self.assertGreater(out["naive_observational_diff"], 0.5)
        # Doubly-Robust AIPW accurately recovers the true causal ATE = -1.5s!
        self.assertAlmostEqual(out["aipw_ate_estimate"], -1.5, delta=0.25)
        # Sensitivity bounds widen monotonically with Gamma
        g1 = out["unmeasured_confounding_sensitivity"][0]
        g3 = out["unmeasured_confounding_sensitivity"][-1]
        self.assertGreater((g3["bound_high"] - g3["bound_low"]), (g1["bound_high"] - g1["bound_low"]))
