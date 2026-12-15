# APEX Intelligence — Unified Backend Audit & Verification Report

Generated on branch `backend/development` from live pipeline execution (`2026-12-15`). Supporting JSON telemetry & full per-race matrices are archived in [`registry/audit_diagnostics_report.json`](../registry/audit_diagnostics_report.json) and [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json).

## 1. Executive Summary

- Remediated all **20 P0 Audit Defects** (#1–#9 Antigravity + #10–#20 Gemini V3) plus **P1 Scientific & Contract Hardening** (`compute_censoring_brier_sensitivity_bounds`, `conflicting_duplicates_detected` abstention, `sanitize_nonfinite_json`, and route identity checks).
- Expanded historical database to **`115 / 115` Grands Prix (`100%` results, laps, race control, weather = `127,857` laps)** and **`72 / 115` full telemetry Parquet races (`36,220,459` rows: `22/22` 2022, `22/22` 2023, `24/24` 2024, `3` 2025, `1` 2026)**.
- **19 models** cleanly retrained on the `54` train / `18` val / `18` internal holdout test split (`90` development races), strictly quarantining **`25` holdout races** (`2025-23..2026-23`; `12,186` overtake / `24,840` laptime / `29,128` outcome rows; `max_psi = 0.0229 STABLE`).

## 2. Historical Coverage Matrix (`2022–2026`)

| Season | Calendared | Results | Laps / RC / Weather | Full Telemetry Parquet | Total Laps | Telemetry Rows |
|---|---:|---:|---:|---:|---:|---:|
| 2022 | 22 | **22 / 22** | **22 / 22** | **22 / 22** | 23,577 | 18,497,818 |
| 2023 | 22 | **22 / 22** | **22 / 22** | **22 / 22** | 24,479 | 8,081,247 |
| 2024 | 24 | **24 / 24** | **24 / 24** | **24 / 24** | 26,629 | 8,267,184 |
| 2025 | 24 | **24 / 24** | **24 / 24** | 3 / 24 | 26,265 | 1,031,340 |
| 2026 | 23 | **23 / 23** | **23 / 23** | 1 / 23 | 26,907 | 342,870 |
| **Total** | **115** | **115 (`100%`)** | **115 (`100%`)** | **72** | **127,857** | **36,220,459** |

## 3. Verification, Leakage Audits & P1 Hardening

- **14-Check Programmatic Leakage Audits**: **14/14 PASSED** (`0` failed, `0` not verifiable) on BOTH the `54/18/18` dev tournament AND the real historical encounter CSV corpus (`PASSED_14_CHECK_LEAKAGE_AUDIT`); `9/9` perturbation invariance checks (`0.0` max delta across `730` rows).
- **Censoring Brier Sensitivity Bounds (P1)**: For operational `ovt-hgb-v1` on test (`total_n=10,097`, `retained_n=9,779`, `censored_n=318`, `censoring_rate=0.0315`), `conditional_retained_brier = 0.0595` with explicit unconditional bounds `[0.0582, 0.0841]` (`width = 0.0259`).
- **Mathematical Conformance & Overtake Adjudication**: `9/9` closed-form reference math checks passed; `validate_overtakes.py` `precision = 1.0, recall = 1.0, f1 = 1.0`.
- **Conflict Abstention & Strict JSON Finiteness**: `LiveStreamProcessor` hashes payloads per `(channel, driver_key, event_ts)` and explicitly emits `abstained=True, abstention_reason="CONFLICTING_DUPLICATE_TELEMETRY"` on same-timestamp payload mismatches; `sanitize_nonfinite_json` converts non-finite `NaN/Inf` values into `None` and detail endpoints reject race/circuit/overtake identity mismatches (`404/409`).
- **Gemini V4.1 & V5 Integration Status**: No Gemini V4.1 or V5 archives were present on the local host (`~/Downloads`, `~/Documents`, `~/Desktop`); original V4 research modules remain strictly excluded per project rules, while `backend/apex/contracts.py` (`2026.12.v3-prep`) and `docs/GEMINI_INTEGRATION_GUIDE.md` remain ready for immediate integration upon delivery.
