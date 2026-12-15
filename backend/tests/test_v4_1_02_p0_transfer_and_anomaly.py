"""V4.1 P0 Audit Tests: M9 Race-Group/Chronological Isolation & Reuse Guards, M7 Exact Bernoulli, Fast-MCD Correlated/Degenerate Cov & MBB CUSUM."""
from __future__ import annotations
import unittest
import numpy as np
from apex.research_v4.anomaly_discovery import AutomatedAnomalyDiscoveryEngine, exact_bernoulli_surprise_pvalues
from apex.research_v4.contracts import RaceLeakageViolation, ValidationReuseViolation
from apex.research_v4.regulation_transfer import RegulationTransferLearner, chronological_race_grouped_split


class TestV41P0TransferAndAnomaly(unittest.TestCase):
    def test_01_m9_blocks_race_group_leakage_chronological_inversion_and_repeated_holdout_or_cal_reuse(self):
        """P0 #6, #7, #8, #9 + Adversarial."""
        rng = np.random.default_rng(7)
        X_src = rng.normal(0, 1, (200, 4)); y_src = rng.integers(0, 2, 200)
        X_tgt = rng.normal(0, 1, (240, 4)); y_tgt = rng.integers(0, 2, 240)
        r_ids = np.repeat([f"R{i}" for i in range(1, 9)], 30)
        r_ord = np.repeat(np.arange(1, 9), 30)
        tr, cal, te = chronological_race_grouped_split(r_ids, r_ord)

        trl = RegulationTransferLearner()
        # 1. Race-group overlap (copying a race_id from train into cal) MUST raise RaceLeakageViolation!
        bad_cal_ids = r_ids[cal].copy(); bad_cal_ids[0] = r_ids[tr][0]
        with self.assertRaises(RaceLeakageViolation):
            trl.fit_and_benchmark(X_src, y_src, X_tgt[tr], y_tgt[tr], X_tgt[cal], y_tgt[cal], X_tgt[te], y_tgt[te], race_ids_train=r_ids[tr], race_ids_cal=bad_cal_ids, race_ids_test=r_ids[te])

        # 2. Chronological inversion (swapping cal & test race orders) MUST raise RaceLeakageViolation!
        with self.assertRaises(RaceLeakageViolation):
            trl.fit_and_benchmark(X_src, y_src, X_tgt[tr], y_tgt[tr], X_tgt[te], y_tgt[te], X_tgt[cal], y_tgt[cal], race_ids_train=r_ids[tr], race_ids_cal=r_ids[te], race_ids_test=r_ids[cal], race_order_train=r_ord[tr], race_order_cal=r_ord[te], race_order_test=r_ord[cal])

        # 3. Reusing train as cal MUST raise ValidationReuseViolation!
        with self.assertRaises(ValidationReuseViolation):
            trl.fit_and_benchmark(X_src, y_src, X_tgt[tr], y_tgt[tr], X_tgt[tr], y_tgt[tr], X_tgt[te], y_tgt[te])

        # 4. Valid first run succeeds, then REPEATED evaluation of the SAME holdout raises ValidationReuseViolation!
        rep = trl.fit_and_benchmark(X_src, y_src, X_tgt[tr], y_tgt[tr], X_tgt[cal], y_tgt[cal], X_tgt[te], y_tgt[te], race_ids_train=r_ids[tr], race_ids_cal=r_ids[cal], race_ids_test=r_ids[te], race_order_train=r_ord[tr], race_order_cal=r_ord[cal], race_order_test=r_ord[te])
        self.assertTrue(rep["validation_isolation_audit"]["chronological_order_verified"])
        with self.assertRaises(ValidationReuseViolation):
            trl.fit_and_benchmark(X_src, y_src, X_tgt[tr], y_tgt[tr], X_tgt[cal], y_tgt[cal], X_tgt[te], y_tgt[te], race_ids_train=r_ids[tr], race_ids_cal=r_ids[cal], race_ids_test=r_ids[te])

    def test_02_exact_bernoulli_surprise_pvalues_are_strictly_super_uniform(self):
        """P0 #10: Verify exact super-uniformity P(p_exact <= u) <= u across varied p in (0, 1)."""
        rng = np.random.default_rng(101)
        p_grid = rng.uniform(0.01, 0.99, size=20000)
        y_draw = (rng.random(20000) < p_grid).astype(int)
        pvals = exact_bernoulli_surprise_pvalues(p_grid, y_draw)
        for u in (0.01, 0.05, 0.10, 0.25, 0.50):
            emp_rate = float(np.mean(pvals <= u))
            self.assertLessEqual(emp_rate, u + 0.015, f"Super-uniformity violated at u={u}: {emp_rate}")
        # Majority outcome MUST yield p_exact == 1.0 (fixing V4 bug!)
        self.assertEqual(float(exact_bernoulli_surprise_pvalues(np.array([0.70]), np.array([1]))[0]), 1.0)
        self.assertAlmostEqual(float(exact_bernoulli_surprise_pvalues(np.array([0.70]), np.array([0]))[0]), 0.30, places=6)

    def test_03_affine_mcd_correlated_anomalies_degenerate_covariance_and_null_fdr(self):
        """P0 #11 & #12 + Adversarial: correlated anomaly off the covariance ridge + singular/NaN covariance abstention + null FDR."""
        rng = np.random.default_rng(202)
        d = 4
        cov = np.full((d, d), 0.90); np.fill_diagonal(cov, 1.0)
        L = np.linalg.cholesky(cov)
        X = rng.normal(0.0, 1.0, size=(200, d)) @ L.T
        # Inject subtle correlated anomalies that lie WITHIN marginal [-2, +2] bounds of every individual feature
        # (so naive coordinate-wise Z-score misses them!) but violate the strong positive correlation!
        anom_idx = [5, 50, 100, 150]
        X[anom_idx] = np.array([1.7, -1.7, 1.6, -1.6])
        eng = AutomatedAnomalyDiscoveryEngine(fdr_alpha=0.05)
        res = eng.detect_corner_anomalies(X, [f"C_{i}" for i in range(200)])
        self.assertEqual(res["status"], "OK")
        flagged_ids = {f["record_id"] for f in res["flagged"]}
        for i in anom_idx:
            self.assertIn(f"C_{i}", flagged_ids)

        # Degenerate / singular / zero-variance / NaN covariance MUST fail closed!
        X_zero_var = X.copy(); X_zero_var[:, 2] = 5.0
        self.assertEqual(eng.detect_corner_anomalies(X_zero_var, [f"C_{i}" for i in range(200)])["status"], "ABSTAIN_DEGENERATE_OR_SINGULAR_COVARIANCE")
        X_collinear = X.copy(); X_collinear[:, 3] = X_collinear[:, 0] + 2.0 * X_collinear[:, 1]
        self.assertEqual(eng.detect_corner_anomalies(X_collinear, [f"C_{i}" for i in range(200)])["status"], "ABSTAIN_DEGENERATE_OR_SINGULAR_COVARIANCE")
        X_nan = X.copy(); X_nan[0, 0] = np.nan
        self.assertEqual(eng.detect_corner_anomalies(X_nan, [f"C_{i}" for i in range(200)])["status"], "ABSTAIN_NONFINITE_VALUES")

        # Null FDR validation suite across i.i.d., rho=0.85, and race-block nulls
        null_rep = eng.validate_fdr_null_calibration(n_reps=20, n=160, d=4, seed=42)
        self.assertLessEqual(null_rep["race_block_null_empirical_fdr_demeaned_by"], null_rep["race_block_null_empirical_fdr_unadjusted_bh"] + 0.05)

    def test_04_mbb_cusum_controls_false_positives_under_ar1_autocorrelation(self):
        """P0 #13: Under stationary AR(1) phi=0.65 (NO structural break), MBB CUSUM avoids excessive false alarms vs i.i.d. permutation."""
        rng = np.random.default_rng(303)
        eng = AutomatedAnomalyDiscoveryEngine(fdr_alpha=0.05)
        mbb_fp, iid_fp = 0, 0
        n_sims = 30
        for s in range(n_sims):
            x = np.zeros(24)
            for t in range(1, 24):
                x[t] = 0.65 * x[t - 1] + float(rng.normal(0.0, 0.12))
            if eng.detect_constructor_regime_shift(list(range(1, 25)), x, n_boot=250, seed=s)["change_detected"]:
                mbb_fp += 1
            # Compare against naive i.i.d. permutation (block_length=1)
            if eng.detect_constructor_regime_shift(list(range(1, 25)), x, n_boot=250, block_length=1, seed=s)["change_detected"]:
                iid_fp += 1
        # Moving-block bootstrap MUST have strictly fewer false positives under AR(1) persistence than i.i.d. permutation!
        self.assertLess(mbb_fp, iid_fp, f"Expected MBB FP ({mbb_fp}) < i.i.d. perm FP ({iid_fp}) under AR(1) phi=0.65")
