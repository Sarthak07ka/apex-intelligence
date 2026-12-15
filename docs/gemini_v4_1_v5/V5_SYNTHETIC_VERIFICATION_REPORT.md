# APEX V5 Motorsport Science — Synthetic Verification & Benchmark Report

> **Provenance:** Measured strictly on `SYNTHETIC_TEST_FIXTURE` datasets to verify mathematical invariants, identifiability guards, and baseline superiority prior to historical 2022–2026 evaluation by ChatGPT, Codex, and Antigravity.

```json
{
  "measured_at_utc": "2026-12-14T23:12:19.990397+00:00",
  "provenance": "SYNTHETIC_TEST_FIXTURE_VERIFICATION_ONLY_NOT_REAL_HISTORICAL_F1",
  "tests_passed": "20/20",
  "test_wall_s": 8.898,
  "Programme_A_vehicle_physics": {
    "specific_power_W_per_kg": {
      "name": "P_eff_over_m",
      "value": 916.15,
      "se": 3.863,
      "ci95": [
        912.939,
        927.428
      ],
      "identifiability": "POINT_IDENTIFIED",
      "units": "W/kg",
      "confounding_note": "Identifiable ratio assuming flat track, zero headwind, full deployment, constant mass; individual power & mass are unidentifiable."
    },
    "drag_proxy_inv_m": {
      "name": "0.5_rho_Cd_A_over_m",
      "value": 0.001047,
      "se": 9e-06,
      "ci95": [
        0.001029,
        0.001061
      ],
      "identifiability": "PROXY_ONLY_CONFOUNDED",
      "units": "1/m",
      "confounding_note": "Confounded with ambient air density rho, headwind, active-aero flap state, and undisclosed fuel mass."
    },
    "rmse_mps2": 0.1312,
    "constant_accel_baseline_rmse_mps2": 3.7868
  },
  "Programme_B_counterfactual_scm": {
    "crn_variance_reduction_ratio": 3266.74,
    "partial_id_bounds_s": [
      0.0981,
      1.7481
    ],
    "simpson_naive_obs_diff_s": 1.6454,
    "simpson_aipw_causal_ate_s": -1.5862
  },
  "Programme_C_driver_constructor_separation": {
    "connected_components": 1,
    "benchmark": {
      "test_n": 36,
      "hierarchical_separation_rmse_s": 0.1207,
      "raw_driver_mean_baseline_rmse_s": 0.3797,
      "car_season_only_baseline_rmse_s": 0.2783,
      "beats_raw_driver_baseline": true,
      "beats_car_only_baseline": true
    }
  },
  "Programme_D_autonomous_discovery_null_audit": {
    "total_null_hypotheses": 60,
    "naive_uncorrected_p05_false_hits": 5,
    "v5_confirmed_false_hits": 0
  },
  "Programme_E_development_and_track_evolution": {
    "bocpd_detected_upgrade_round": 10,
    "kalman_mae_s": 0.0965,
    "rolling3_ma_mae_s": 0.2311,
    "static_mean_mae_s": 0.289
  },
  "Programme_F_championship_intelligence_22_cars": {
    "invariants": {
      "max_session_points_conservation_err": 0.0,
      "max_wdc_wcc_accounting_identity_err": 0.0,
      "wdc_title_prob_sum": 1.0,
      "wcc_title_prob_sum": 1.0,
      "wdc_doubly_stochastic_max_err": 0.0,
      "wcc_doubly_stochastic_max_err": 0.0
    },
    "correlated_wcc_sd": 61.72,
    "uncorrelated_baseline_wcc_sd": 31.54,
    "baseline_leader": "TEAM_01",
    "post_upgrade_leader": "TEAM_02"
  }
}
```
