# Predictive Intelligence & Zero-Leakage Methodology

## 1. Zero-Leakage Guarantee (9-Check Framework)
Every predictive feature at `(season, round_number, lap_number)` uses pre-race scheduled lap counts (`races.total_laps`) and observations at or prior to `lap_number`, keeping missing observations as `NaN` alongside explicit binary missingness flags (`has_prev_interval`, `has_lap_times`, `has_tyre_life`, `has_gap_to_leader`, `has_interval_obs`) and train-fit `SimpleImputer`.
- **9-Check Causality & Invariance Audit (`audit_zero_leakage`)**: Tests future-horizon perturbation invariance across all 4 targets (`overtake`, `laptime_unconditional`, `laptime_conditional_green`, `outcome`), truncation prefix invariance, and same-lap peer independence (`0.0` max_delta, exact row invariance).
- **4-Way Chronological Separation**: `44` Train / `14` Validation & Calibration / `15` Internal Holdout Test races + **`10` Quarantined External Codex Audit Holdout races** (`2025-23` through `2026-08`; `4,821` overtake / `9,875` laptime / `11,551` outcome rows) tracked by SHA-256 fingerprints in `registry/codex_audit_holdout.json`. Every `.pkl` artifact embeds `dataset_sha256` and `codex_audit_holdout_sha256`.

## 2. Competing Model Families, Dual Lap Cohorts & Release Gates
- **Overtake Forecasting (`overtake_3laps`)**: BaseRateBaseline, GapClosingHeuristic, LogisticRegression, RandomForest, HistGradientBoosting, ExtraTrees, CompetingRiskOvertakeSurvival (`ovt-competing-risk-v1`), CalibratedBlendEnsemble (`ovt-ensemble-v1`, `SHADOW_CHALLENGER`). Operational champion: `ovt-rf-v1` (test `ROC-AUC 0.8247`, `Brier 0.0953`, `ECE 0.0289`, `n=8219`).
- **Next-Lap Pace Forecasting (Dual Cohorts)**:
  - **Unconditional Next Lap (`next_lap_unconditional_ms`)**: Operational `lap-uncond-hgb-v1` (`MAE 1284.1 ms` vs `1418.9 ms` persistence, `PI80=0.8123`, `n=14302`).
  - **Conditional Green-Flag Next Lap (`next_lap_conditional_green_ms`)**: Explicitly isolated as `CONDITIONAL_GREEN_ONLY` (`lap-green-hgb-v1`, `MAE 1282.1 ms` vs `1343.0 ms` persistence, `n=14242`) and never promoted as an unconditional operational forecaster.
- **Dynamic Race Outcome (`top10_finish`)**: `out-hgb-v1` (`OPERATIONAL`, `ROC-AUC 0.9353`, `Brier 0.0972`, `n=15973`).

## 3. Regulation-Era Drift & Prospective Ledger
- `RegulationDriftMonitor` tracks Population Stability Index (PSI) between `2022–2025` and `2026+` (`max PSI = 0.0508`, `STABLE`).
- Prospective live/emulator predictions are SHA-256 hash-chained (`prospective_forecasts`) prior to horizon expiry.
