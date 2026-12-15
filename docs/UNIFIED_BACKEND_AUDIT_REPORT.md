# APEX Intelligence — Unified Backend Audit & Verification Report

Generated from live pipeline execution (`2026-12-15`). Supporting JSON telemetry & full per-race matrices are archived in [`registry/audit_diagnostics_report.json`](../registry/audit_diagnostics_report.json) and [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json).

## 1. Executive Summary

All **20 P0 Audit Defects** (#1–#9 Antigravity + #10–#20 Gemini V3) have been remediated in one unified backend (`backend/apex/`), historical data coverage was expanded across **2022–2026**, **19 predictive models** were cleanly retrained under strict chronological race-grouped splits excluding the 10-race Codex holdout, and clean **Priority 3 versioned integration contracts** (`2026.12.v3-prep`) are staged for upcoming Gemini **V4.1** and **V5** drops while keeping original **V4** research strictly excluded.

## 2. Historical Coverage Matrix (2022–2026)

| Season | Calendared | Results | Laps / RC / Weather | Full Telemetry Parquet | Total Laps | Telemetry Rows |
|---|---:|---:|---:|---:|---:|---:|
| 2022 | 22 | 22 | 22 / 22 | 0 | 23,577 | 0 |
| 2023 | 22 | 22 | 22 / 22 | **22 / 22** | 24,479 | 8,081,247 |
| 2024 | 24 | 24 | 24 / 24 | **24 / 24** | 26,629 | 8,267,184 |
| 2025 | 24 | 23 | 24 / 24 | 3 / 24 | 26,265 | 1,031,340 |
| 2026 | 23 | 23 | 8 / 23 | 1 / 8 | 9,329 | 342,870 |
| **Total** | **115** | **114** | **100** | **50** (`173.42 MB`) | **110,279** | **17,722,641** |

Detailed coverage & `NaN` missingness rules are documented in [`docs/DATA_COVERAGE.md`](DATA_COVERAGE.md).

## 3. Data Quality, Telemetry Missingness & Non-Circularity

- **Telemetry Missingness**: Mean `speed_nan_pct = 0.0%`, `brake_nan_pct = 0.0%`, `xy_nan_pct = 0.005%` (non-zero preserved gaps up to `0.07%` in `2024 R24`). Missing telemetry stays `NaN` / nullable `Int16` / `boolean` (no zero-speed substitution, no interpolation across `>2.5s` XY or `>3.0s` speed gaps).
- **Non-Circular Cross-Corner Overtake Validation**:
  - Real corpus (`16,963` position swaps): `3,780` `GENUINE_ON_TRACK`, `11,683` `PIT_CYCLE`, `815` `OPENING_LAP`, `472` `SC_VSC_EXCHANGE`, `92` `RETIREMENT`, `69` `TEMPORARY_EXCHANGE`, `47` `POSITION_RETURNED`, and `5` `UNRESOLVED`.
  - Adjudicated 10-case benchmark: `TP=3, FP=0, FN=0, TN=7` (**Precision 1.0, Recall 1.0, F1 1.0**).
  - Heuristic overtake confidence is explicitly flagged `confidence_is_calibrated = False` (`HEURISTIC_EVIDENCE_SCORE`) alongside `CORROBORATED / PROBABLE / UNRESOLVED` tiers.

## 4. P0 Defect Remediation Summary (#1–#20)

| Defect | Resolution & Evidence |
|---|---|
| **P0 #1** Empty-dev fallback | Removed all fallbacks to complete datasets; fail-closed status `FAILED_CLOSED_INSUFFICIENT_DEV_DATA` verified in `test_p0_01_fail_closed_when_dev_partition_empty`. |
| **P0 #2–#4** Future overtake eligibility, censoring & pre-race distance | Removed `(att_code, ln+1)` survival filter; added explicit `PASS_CONVERTED / PIT_STOP_ABORT / DEFENDED_OR_BROKEN / CENSORED` states; pre-race `races.total_laps` preserved (`2022 R18 = 53`). |
| **P0 #5** Zero telemetry & unbounded interpolation | Eliminated all `nan_to_num(speed, 0)` and `.fillna(0)`; gaps `>2.5s` (`XY`), `>3.0s` (`distance_m`), `>120m` (lap compare) remain `NaN`. |
| **P0 #6** Uncalibrated overtake confidence | Added `CORROBORATED / PROBABLE / UNRESOLVED` tiers + explicit `confidence_is_calibrated=False` disclosure. |
| **P0 #7** Live auth, cursors, backpressure & transitions | Implemented 401/403 `token_refresh_fn`, `checkpoint_cursors()` / `restore_cursors()`, session transition resets, and `race_control`/`pit` preservation under backpressure (`_apply_telemetry` handles raw `driver_number`). |
| **P0 #8–#9** Test immutability & holdout provenance | `conftest.py` + `test_isolation_guard.py` snapshot & assert 0 byte mutations across DB, WAL, `.pkl`, Parquet, and `registry/*.json`; 10 holdout races fingerprinted in `codex_audit_holdout.json`. |
| **P0 #10–#12, #20** 14-check leakage & fail-closed runner | Ternary `PASSED/FAILED/NOT_VERIFIABLE` (missing metadata never silent-passes); `CHECK-09` `HoldoutAuditDB` wired in; `guard_no_audit_feature_screening` blocks holdout feature tuning; `conformance_runner.py` fails closed on incomplete schema/audits; fixed `CHECK-10` aborted-formation false positive (`2025-11`). |
| **P0 #13–#14** Competing risks & IPCW | Horizon overflow (`duration_steps > max_steps -> y=0, w=1/G(T)`) and exact weighted IPCW Brier/ECE verified against hand calculations (`9/9` closed-form checks pass). |
| **P0 #15–#16** Cross-corner network & origin detector | Race-grouped `GroupKFold` with pre-event features & cluster SEs; `ObservationBasedOriginDetector` emits `UNRESOLVED_INSUFFICIENT_TELEMETRY` on incomplete upstream segments. |
| **P0 #17–#19** Shadow gate, causal HMM & SQLite ledger | Cluster-block bootstrap & Wilcoxon (`clusters >= 5`); `CausalOnlineHMMMapMatcher` strictly separated from offline Viterbi `HMMCircuitMapMatcher`; `0`-ResourceWarning `contextlib.closing()` + `RLock + BEGIN IMMEDIATE` ledger. |

## 5. Mathematical Conformance, Predictive & Performance Benchmarks

- **Closed-Form Reference Math Checks**: **9/9 PASSED** (`dersimonian_laird_tau_sq_exact`, `dersimonian_laird_fe_mean_exact`, `cvar_upper_80_exact`, `smooth_points_exact`, `fia_2026_mguk_limit_3`, `fia_2027_mguk_limit_2`, `kish_ess_exact`, `competing_risk_horizon_overflow_y0`, `competing_risk_ipcw_exact_weights`).
- **Real-Data Leakage Audits**: `14/14 PASSED` on tournament dev (`54/18/18` races) AND `14/14 PASSED` on full `53,032`-row real encounter CSV (`PASSED_14_CHECK_LEAKAGE_AUDIT`); `9/9` perturbation invariance checks `0.0` max delta.
- **API & Engine Latencies**: `/overview` `77.38 ms`, `/races` `17.93 ms`, `/telemetry/compare` `60.88 ms`, `/replay(300s)` `608.61 ms`, `strategy_sim 200mc` `64.10 ms`, `/backtest warm` `138.28 ms` (`49` OpenAPI routes, `8` Priority 3 contract domains).
- **Reproducible Research (`RES-001`..`RES-006`)**: `RES-001` (`n=11,851`, race-cluster `p=0.0005`, `+37.0 pp`), `RES-002` (`n=1,606`, `91.3%` upstream origin, `p=1e-06`), `RES-003` (`60.1%` defensive retention), `RES-004` (`n=1,963`, Spearman `rho=0.763`), `RES-005` (`25` circuits `10.3%–29.4%`), `RES-006` (`n=1,715`, weak `r=-0.064`, `p=0.0078`).

## 6. Remaining Blockers & Gemini V4.1 / V5 Readiness

- **High Severity**: None on core offline historical analytics, anti-leakage, or predictive pipelines.
- **Medium Severity**:
  1. `21/24` 2025 races and `7/8` 2026 races lack high-frequency car/location Parquet telemetry (laps/tyres/weather/RC are present; expandable anytime via `expand_historical_coverage.py`).
  2. Live GP streaming (`OpenF1LiveProvider` with paid `OPENF1_API_KEY`) cannot be verified against a live race broadcast offline and remains verified via emulator + fault-injection harnesses.
- **Low Severity**:
  1. `2025 R07` Emilia Romagna GP has `1,207` lap rows while `session_results` has `0` rows.
- **Gemini V4.1 & V5 Integration**: Original V4 research modules remain excluded. Full step-by-step integration instructions and Priority 3 contract requirements are documented in [`docs/GEMINI_INTEGRATION_GUIDE.md`](GEMINI_INTEGRATION_GUIDE.md).
