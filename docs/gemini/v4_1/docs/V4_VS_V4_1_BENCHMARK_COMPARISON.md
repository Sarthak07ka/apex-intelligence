# V4.0 (Preserved) vs. V4.1 (Corrected) Synthetic Benchmark Comparison

> **Audit Integrity Notice:** Original V4.0 synthetic numbers are preserved verbatim below alongside new V4.1 corrected synthetic numbers. Nothing has been artificially tuned to look better; where strict leakage removal or genuine calibration changes a metric, the exact observed value is reported.

```json
{
  "measured_at_utc": "2026-12-15T07:26:29.631908+00:00",
  "provenance": "SYNTHETIC_TEST_FIXTURE_VERIFICATION_ONLY",
  "tests_passed": "28/28",
  "test_wall_s": 28.92,
  "preserved_v4_0_baseline_results": {
    "note": "Original V4.0 synthetic metrics preserved verbatim for audit transparency (NOT overwritten).",
    "v4_0_M2_pass_bss": 0.2251,
    "v4_0_M3_ridge_brier": 0.1451,
    "v4_0_M5_uncalibrated_pi90_coverage": 0.9836,
    "v4_0_M9_leaked_val_transfer_brier": 0.1701
  },
  "new_v4_1_corrected_synthetic_results": {
    "M2_ipcw_pass_weighted_ece": 0.06121,
    "M2_ipcw_pass_bss": 0.136,
    "M3_laplace_eb_variance_components": {
      "car": 0.13406,
      "circuit": 1.34791,
      "driver_attack": 0.84752,
      "driver_defend": 1.69118
    },
    "M3_laplace_eb_brier": 0.1427,
    "M3_context_only_brier": 0.1831,
    "M5_uncalibrated_pi90_coverage": 0.9745,
    "M5_uncalibrated_status": "OVERCONSERVATIVE_OUTSIDE_84_95_BAND",
    "M5_split_conformal_calibrated_pi90_coverage": 0.8873,
    "M5_split_conformal_status": "WITHIN_84_95_TARGET_BAND",
    "M7_ar1_cusum_false_positives_out_of_30": {
      "mbb_cusum_fp": 4,
      "naive_iid_perm_fp": 16
    },
    "M9_strict_isolated_race_grouped_transfer": {
      "laplace_fisher_transfer": {
        "brier": 0.1705,
        "log_loss": 0.5108,
        "ece": 0.03734
      },
      "source_only_baseline": {
        "brier": 0.2418,
        "log_loss": 0.7547,
        "ece": 0.16182
      },
      "target_only_baseline": {
        "brier": 0.1776,
        "log_loss": 0.5252,
        "ece": 0.05766
      },
      "unweighted_pooled_baseline": {
        "brier": 0.2115,
        "log_loss": 0.6294,
        "ece": 0.1096
      }
    },
    "M9_validation_isolation_audit": {
      "inner_cv_partition": "X_tgt_train_ONLY",
      "calibration_partition": "X_tgt_val_STRICTLY_DISJOINT",
      "preprocessing_fitted_in_fold": true,
      "cv_scheme": "RACE_GROUPED_5_FOLD_CV",
      "race_grouped_enforced": true,
      "chronological_order_verified": true,
      "holdout_signature": "46b5c59f0b62d3dbc4cf"
    },
    "M7_null_fdr_validation_hardin_rocke_f": {
      "n_reps": 30,
      "n": 160,
      "d": 4,
      "nominal_alpha": 0.05,
      "iid_gaussian_null_empirical_fdr_bh": 0.1,
      "correlated_rho85_null_empirical_fdr_bh": 0.0,
      "race_block_null_empirical_fdr_unadjusted_bh": 0.0333,
      "race_block_null_empirical_fdr_by": 0.0333,
      "race_block_null_empirical_fdr_demeaned_by": 0.0
    }
  }
}
```
