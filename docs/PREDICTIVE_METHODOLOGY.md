# Predictive Intelligence & Zero-Leakage Methodology

## 1. Zero-Leakage Guarantee
Every predictive feature at `(season, round_number, lap_number)` is derived strictly from observations available at or prior to the end of `lap_number`.
- **Causality Invariance Audit (`audit_zero_leakage`)**: Perturbs all future laps `> cutoff_lap` (`lap_time_ms`, `interval_s`, `position`) and asserts `max |feature_before - feature_after| == 0.0`.
- **Chronological Race-Grouped Splits**: 60% earliest races (Train), 20% middle races (Validation / Ensemble Weight Tuning / Conformal Calibration), 20% latest races (Untouched Chronological Holdout).

## 2. Competing Model Families & Release Gates
- **Overtake Forecasting (`overtake_3laps`)**: BaseRateBaseline, GapClosingHeuristic, LogisticRegression, RandomForest, HistGradientBoosting, ExtraTrees, CalibratedBlendEnsemble.
  - **Release Gate**: Must pass `leakage_audit_passed == True`, `brier_score < baseline_brier`, `roc_auc >= 0.62`, and `ece <= 0.12`. Otherwise demoted to `RESEARCH_ONLY`.
- **Next-Lap Pace Forecasting (`next_lap_ms`)**: PersistenceBaseline, Rolling3MedianBaseline, RidgeConformal (split-conformal 80% interval), HistGBQuantile (`alpha=0.10/0.90`).
  - **Release Gate**: Must beat `PersistenceBaseline` MAE and pass leakage audit.
- **Dynamic Race Outcome (`top10_finish`)**: PositionPersistenceBaseline, LogisticRegression, HistGradientBoosting.

## 3. Prospective Evaluation
Live and Historical Stream Emulator forecasts are persisted to SQLite `prospective_forecasts` BEFORE the +3-lap horizon expires and scored immutably once `lap + 3` is observed.
