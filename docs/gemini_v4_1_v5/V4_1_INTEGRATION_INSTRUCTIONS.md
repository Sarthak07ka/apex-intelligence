# APEX V4.1 Patch — Integration & Real-Data Validation Instructions (For Antigravity & Codex)

## 1. Applying the V4.1 Correction Patch
Replace the files in Antigravity's `backend/apex/research_v4/` with the 11 corrected source files from `apex_v4_1_correction_patch/backend/apex/research_v4/`. All V4 class names remain backward-compatible, with three intentional fail-closed breaking checks in `CAUSAL_LIVE_FORECAST` mode:
1. `UnifiedApexPredictor.predict_coherent_battle_and_race()` now **requires** `stint_observation_ts_s` (and an observation timestamp inside `encounter_features`) in `CAUSAL_LIVE_FORECAST` mode; omitting timestamps raises `CausalBoundaryViolation`.
2. `DefensiveCompetingRiskModel` defaults to `n_boot_ensemble=15` to supply genuine epistemic uncertainty; if instantiated with `n_boot_ensemble=0`, `UnifiedApexPredictor` fails closed (`abstained=True`, `GENUINE_EPISTEMIC_UNCERTAINTY_UNAVAILABLE`).
3. `RegulationTransferLearner.fit_and_benchmark()` treats `X_tgt_val` as a strictly disjoint calibration partition and blocks repeated holdout evaluation (`ValidationReuseViolation`) or race overlap (`RaceLeakageViolation`).

## 2. Running Regression + Adversarial Tests
```bash
unzip APEX_GEMINI_V4_1_CORRECTION_PATCH.zip
cd apex_v4_1_correction_patch
PYTHONPATH=backend:tests python3 -m unittest discover -s tests -p 'test_v4*.py' -v
```

## 3. Executable Real-Data Validation Requirements (Cannot Be Resolved Without Real 2022–2026 F1 Data)
Before promoting ANY V4.1 module to `OPERATIONAL_VALIDATED`, Antigravity must execute on real observed 2022–2026 F1 datasets:
- **M4 (`CoupledRaceOutcomeSimulator`):** Remains `UNVALIDATED_ILLUSTRATIVE_ASSUMPTIONS` until `SimulatorAssumptions` and `CompoundDegradationSpec` are calibrated on 2022–2026 stints and `evaluate_chronological_races()` beats `UncoupledPaceRolloutBaseline` across $\ge 10$ chronological holdout races.
- **M5 (`StateSpaceTyreCliffForecaster`):** Run `fit_conformal_calibration()` on historical 2022–2024 stints and verify empirical PI90 coverage sits inside `[0.84, 0.95]` on untouched 2025–2026 stints.
- **M7 (`AutomatedAnomalyDiscoveryEngine`):** Use `fdr_method="BY"` and `race_ids` demeaning on real telemetry; verify real null calibration via `tests/v4_1_real_data_validator.py --corner-csv <corners.csv>`.
- **M9 (`RegulationTransferLearner`):** Execute `tests/v4_1_real_data_validator.py --transfer-source-csv <2022_2025.csv> --transfer-target-csv <2026.csv>` with real `race_id` and `race_chronological_order` columns.
