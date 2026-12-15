# APEX Intelligence — Unified Backend Audit & Verification Report

Generated on branch `backend/development` from live pipeline execution (`2026-12-15`). Supporting JSON telemetry & full per-race matrices are archived in [`registry/audit_diagnostics_report.json`](../registry/audit_diagnostics_report.json), [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json), and [`registry/v4_1_v5_real_validation.json`](../registry/v4_1_v5_real_validation.json).

## 1. Executive Summary

- Remediated all **20 P0 Audit Defects** (#1–#9 Antigravity + #10–#20 Gemini V3) plus **P1 Scientific & Contract Hardening** (`compute_censoring_brier_sensitivity_bounds`, `conflicting_duplicates_detected` abstention, `sanitize_nonfinite_json`, route identity checks, and operational `.pkl` provenance gating).
- Expanded historical database to **`115 / 115` Grands Prix (`100%` results, laps, race control, weather, and full car + location Parquet telemetry = `127,857` laps and `52,226,219` telemetry rows across 2022–2026)**.
- **19 models** cleanly retrained on the `54` train / `18` val / `18` internal holdout test split (`90` development races), strictly quarantining **`25` holdout races** (`2025-23..2026-23`; `12,186` overtake / `24,840` laptime / `29,128` outcome rows; `max_psi = 0.0229 STABLE`).
- Integrated **Gemini V4.1 (`apex.research_v4`)**, **Gemini V5 (`apex.science_v5`)**, and the **Independent Validation Framework (`apex.validation`)** with original V4 strictly excluded and real-data validation executed on the 90-race development partition (`2022-01..2025-22`) without touching the 25-race Codex holdout.

## 2. Historical Coverage Matrix (`2022–2026`)

| Season | Calendared | Results | Laps / RC / Weather | Full Telemetry Parquet | Total Laps | Telemetry Rows |
|---|---:|---:|---:|---:|---:|---:|
| 2022 | 22 | **22 / 22** | **22 / 22** | **22 / 22** | 23,577 | 18,497,818 |
| 2023 | 22 | **22 / 22** | **22 / 22** | **22 / 22** | 24,479 | 8,081,247 |
| 2024 | 24 | **24 / 24** | **24 / 24** | **24 / 24** | 26,629 | 8,267,184 |
| 2025 | 24 | **24 / 24** | **24 / 24** | **24 / 24** | 26,265 | 8,188,978 |
| 2026 | 23 | **23 / 23** | **23 / 23** | **23 / 23** | 26,907 | 9,190,992 |
| **Total** | **115** | **115 (`100%`)** | **115 (`100%`)** | **115 (`100%`)** | **127,857** | **52,226,219** |

## 3. Verification, Leakage Audits, P1 Hardening & V4.1/V5 Validation

- **14-Check Programmatic Leakage Audits**: **14/14 PASSED** (`0` failed, `0` not verifiable) on BOTH the `54/18/18` dev tournament AND the real historical encounter CSV corpus (`PASSED_14_CHECK_LEAKAGE_AUDIT`); `9/9` perturbation invariance checks (`0.0` max delta across `730` rows).
- **Censoring Brier Sensitivity Bounds (P1)**: For operational `ovt-hgb-v1` on test (`total_n=10,097`, `retained_n=9,779`, `censored_n=318`, `censoring_rate=0.0315`), `conditional_retained_brier = 0.0595` with explicit unconditional bounds `[0.0582, 0.0841]` (`width = 0.0259`); overall test `ROC-AUC = 0.896`, `Brier = 0.0583`, `ECE = 0.0239`.
- **Mathematical Conformance & Overtake Adjudication**: `9/9` closed-form reference math checks passed; `validate_overtakes.py` `precision = 1.0, recall = 1.0, f1 = 1.0`.
- **Gemini V4.1 & V5 Integration & Real-Data Findings**:
  - **V4.1 M5 (`StateSpaceTyreCliffForecaster`)**: Split-conformal PI90 calibrated on `15,697` 2022–2024 stint laps achieved `0.8929` empirical coverage on `13,483` out-of-sample 2025 R01–R22 laps (`WITHIN_84_95_TARGET_BAND`) and beat expanding OLS (`0.5131s < 0.7037s`), but did not beat persistence MAE (`0.4510s`) -> honestly kept `REMAINS_RESEARCH_ONLY`.
  - **V4.1 M7 (`AutomatedAnomalyDiscoveryEngine`)**: Evaluated `892` dev corner records with Benjamini-Yekutieli FDR and race-block demeaning (`55` candidate anomalies flagged for investigation).
  - **V4.1 M9 (`RegulationTransferLearner`)**: On chronological race-grouped `2022-23 -> 2024-25 R22` sub-era transfer, Laplace-Fisher transfer (`Brier=0.0671`, `LogLoss=0.2345`, `ECE=0.01557`) outperformed `source_only`, `target_only`, and `unweighted_pooled` baselines; true 2026 transfer remains untouched inside the 25-race Codex holdout.
  - **V5 Programme A (`VehiclePhysicsEngine`) & Programme C (`DriverConstructorSeparationModel`)**: Evaluated on observed dev telemetry (`2025_R01_BOR_L39`) and `1,745` driver-race residuals; cross-season out-of-sample `DriverConstructorSeparationModel` on unseen 2025 car-seasons returned `FAILED_VALIDATION` against `ADV-12A` simple baselines and was honestly not promoted.
