# Frozen Model-Specific Acceptance Criteria (`1.0.0-frozen`)

> **Frozen Criteria SHA-256:** `c200aa9118dd28b4d3e7649018e25620f4ad5a583011a20b1455c920305987c6`
> **Lockfile:** `schemas/FROZEN_ACCEPTANCE_CRITERIA_V1.json`
> Any post-freeze modification triggers a `CRITICAL` `CRIT-TAMPER` defect and blocks promotion automatically.

| Model Family | Primary Metric | Mandatory Baseline(s) | Min Samples (Races) | Max ECE | PI90 Band | Min Skill vs Baseline | Max Era Drop |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `anomaly_and_autonomous_discovery` | `empirical_fdr` | `naive_2sigma_or_unadjusted_p05` | 80 (4) | N/A | N/A | $\ge 0.05$ (point) | $\le 0.1$ |
| `championship_forecasting` | `title_brier` | `static_standings_extrapolation`, `uncorrelated_teammate_sim` | 40 (4) | 0.1 | N/A | $\ge 0.03$ (point) | $\le 0.15$ |
| `competing_risks_attack_defence` | `ipcw_pass_brier` | `aalen_johansen_marginal_cif` | 150 (5) | 0.1 | N/A | $\ge 0.05$ (CI>0) | $\le 0.1$ |
| `driver_constructor_separation` | `rmse_s` | `raw_driver_mean`, `car_season_only_mean` | 120 (5) | N/A | N/A | $\ge 0.05$ (CI>0) | $\le 0.15$ |
| `next_lap_time` | `mae_s` | `fuel_adjusted_persistence`, `expanding_ols_linear` | 200 (5) | N/A | [0.84, 0.95] | $\ge 0.03$ (CI>0) | $\le 0.15$ |
| `opponent_pit_stop` | `brier` | `compound_median_pit_window_kernel` | 250 (5) | 0.06 | N/A | $\ge 0.02$ (CI>0) | $\le 0.1$ |
| `overtaking_multi_horizon` | `mean_horizon_brier` | `horizon_climatology`, `independent_per_horizon_logit` | 150 (5) | 0.08 | N/A | $\ge 0.05$ (CI>0) | $\le 0.1$ |
| `race_strategy_simulation` | `mean_rps` | `static_current_order`, `uncoupled_pace_rollout` | 100 (5) | 0.09 | N/A | $\ge 0.05$ (CI>0) | $\le 0.12$ |
| `regulation_era_transfer` | `target_holdout_brier` | `source_only_zero_shot`, `target_only`, `unweighted_pooled` | 120 (4) | 0.09 | N/A | $\ge 0.02$ (CI>0) | $\le 0.1$ |
| `tyre_degradation_and_cliff` | `cliff_brier` | `compound_age_cliff_climatology`, `expanding_ols_pace` | 180 (5) | 0.09 | [0.84, 0.95] | $\ge 0.05$ (CI>0) | $\le 0.12$ |

## Fail-Closed 5-State Promotion Rules
1. **`OPERATIONALLY_VALIDATED`**: Reachable ONLY on cryptographically attested `OBSERVED` F1 data with `0` CRITICAL defects, `0` HIGH defects, sufficient sample & race-cluster power, and 100% frozen scientific gates passed.
2. **`RESEARCH_ONLY`**: Clean `SYNTHETIC_TEST_FIXTURE` verifications (strictly capped here regardless of score) OR `OBSERVED` models passing all critical integrity checks while missing one or more operational precision/CI thresholds.
3. **`INSUFFICIENT_EVIDENCE`**: `0` CRITICAL defects, but `sample_size < min_samples` or `race_clusters < min_race_clusters`.
4. **`FAILED_VALIDATION`**: Any `CRITICAL` defect (leakage, holdout contamination/reuse, provenance spoofing, criteria tampering, invalid censoring, severe coverage/calibration collapse, or underperforming a simple baseline).
5. **`SUSPENDED_DUE_TO_DETERIORATION`**: Any previously `OPERATIONALLY_VALIDATED` model whose subsequent evaluation exhibits deterioration or fails any operational gate.
