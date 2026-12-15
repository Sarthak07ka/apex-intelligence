from __future__ import annotations
import unittest
import numpy as np
from apex.research_v4.anomaly_discovery import AutomatedAnomalyDiscoveryEngine
from apex.research_v4.explainability_uncertainty import ExplainabilityAndUncertaintyEngine
from apex.research_v4.regulation_transfer import RegulationTransferLearner


class TestV4AnomalyExplainabilityAndTransfer(unittest.TestCase):
    def test_01_anomaly_discovery_fast_mcd_exact_bernoulli_and_mbb_cusum(self):
        rng = np.random.default_rng(55)
        X = rng.normal(0.0, 1.0, size=(200, 4))
        true_anom = np.zeros(200, dtype=bool)
        anom_idx = [10, 45, 90, 130, 175]
        X[anom_idx] += np.array([5.5, -5.0, 5.2, 4.8])
        true_anom[anom_idx] = True

        eng = AutomatedAnomalyDiscoveryEngine(fdr_alpha=0.05)
        bench = eng.benchmark_fdr_vs_naive_2sigma(X, true_anom)
        self.assertTrue(bench["strictly_lower_false_discovery_rate"])
        self.assertEqual(bench["affine_mcd_fdr"]["recall"], 1.0)

        probs = np.full(100, 0.50); outcomes = np.tile([0, 1], 50)
        probs[7] = 0.0003; outcomes[7] = 1
        surp = eng.detect_encounter_surprise_anomalies([f"E_{i}" for i in range(100)], probs, outcomes)
        self.assertTrue(any(f["encounter_id"] == "E_7" for f in surp["flagged"]))

        rounds = list(range(1, 21))
        pace_res = np.concatenate([rng.normal(0.35, 0.08, 9), rng.normal(-0.25, 0.08, 11)])
        cp = eng.detect_constructor_regime_shift(rounds, pace_res)
        self.assertEqual(cp["method"], "CIRCULAR_MOVING_BLOCK_BOOTSTRAP_CUSUM")
        self.assertTrue(cp["change_detected"])
        self.assertIn(cp["estimated_changepoint_round"], (9, 10, 11))

    def test_02_exact_shapley_efficiency_law_of_total_variance_and_abstention_triggers(self):
        rng = np.random.default_rng(66)
        X_bg = rng.normal(0.0, 1.0, size=(120, 4))
        w = np.array([1.2, -0.8, 0.5, 0.0])
        predict_fn = lambda M: 1.0 / (1.0 + np.exp(-(M @ w)))

        exp = ExplainabilityAndUncertaintyEngine(["f0", "f1", "f2", "f3_dummy"])
        exp.fit_reference_distribution(X_bg)
        sh = exp.compute_exact_shapley(predict_fn, np.array([1.5, -1.0, 0.8, 2.0]))
        self.assertLess(sh["efficiency_axiom_error"], 1e-9)
        self.assertAlmostEqual(next(a["shapley_value"] for a in sh["attributions"] if a["feature"] == "f3_dummy"), 0.0, places=9)

        unc = exp.decompose_uncertainty(np.array([0.2, 0.4, 0.6, 0.8]))
        self.assertLess(unc["total_variance_identity_error"], 1e-10)
        self.assertTrue(exp.evaluate_abstention_gate(np.zeros(4), None, 1.0)["abstained"])
        self.assertTrue(exp.evaluate_abstention_gate(np.zeros(4), np.full(5, 0.5), completeness_ratio=0.50)["abstained"])
        self.assertTrue(exp.evaluate_abstention_gate(np.array([12.0, -10.0, 9.0, 8.0]), np.full(5, 0.5), 1.0)["abstained"])
        self.assertTrue(exp.evaluate_abstention_gate(np.zeros(4), np.array([0.1, 0.9, 0.2, 0.8]), 1.0)["abstained"])
        self.assertFalse(exp.evaluate_abstention_gate(np.zeros(4), np.array([0.48, 0.50, 0.52]), 1.0)["abstained"])

    def test_03_laplace_transfer_strict_isolation_beats_baselines(self):
        rng = np.random.default_rng(99)
        X_src = rng.normal(0.0, 1.0, size=(800, 5))
        y_src = (rng.random(800) < (1.0 / (1.0 + np.exp(-(X_src @ np.array([-1.4, 0.9, 0.7, 1.1, -0.4])))))).astype(int)
        X_tgt = rng.normal(0.25, 1.0, size=(480, 5))
        y_tgt = (rng.random(480) < (1.0 / (1.0 + np.exp(-(0.85 + X_tgt @ np.array([-1.35, 0.95, 0.72, -0.45, -0.42])))))).astype(int)
        # Assign 12 chronological target races (40 rows/race): R1..R5 train, R6..R7 cal, R8..R12 holdout!
        r_ids = np.repeat([f"R26_{i:02d}" for i in range(1, 13)], 40)
        r_ord = np.repeat(np.arange(1, 13), 40)
        tr = r_ord <= 5; cal = (r_ord >= 6) & (r_ord <= 7); te = r_ord >= 8

        trl = RegulationTransferLearner()
        rep = trl.fit_and_benchmark(
            X_src, y_src,
            X_tgt[tr], y_tgt[tr], X_tgt[cal], y_tgt[cal], X_tgt[te], y_tgt[te],
            feature_names=["gap_s", "closing_rate", "tyre_delta", "overtaking_aid", "traffic"],
            race_ids_train=r_ids[tr], race_ids_cal=r_ids[cal], race_ids_test=r_ids[te],
            race_order_train=r_ord[tr], race_order_cal=r_ord[cal], race_order_test=r_ord[te],
        )
        self.assertTrue(rep["validation_isolation_audit"]["preprocessing_fitted_in_fold"])
        self.assertTrue(rep["validation_isolation_audit"]["race_grouped_enforced"])
        self.assertTrue(rep["transfer_beats_source_only"])
        self.assertTrue(rep["transfer_beats_target_only"])
        self.assertTrue(rep["transfer_beats_unweighted_pooled"])
