# Predictive Intelligence & Zero-Leakage Methodology

## 1. Zero-Leakage Guarantee (14-Check V3 + 9-Check Invariance Frameworks)

Every predictive feature at `(season, round_number, lap_number)` uses strictly pre-race scheduled lap counts (`races.total_laps`) and causal observations at or prior to `lap_number`. Missing observations remain `NaN` alongside explicit missingness indicators (`has_prev_interval`, `has_lap_times`, `has_tyre_life`, `has_gap_to_leader`, `has_interval_obs`) and train-fit `SimpleImputer`.

- **9-Check Causality & Invariance Audit (`audit_zero_leakage`)**: Verified `0.0` max perturbation delta and exact row invariance across `730` longitudinal test rows (`overtake`, `laptime_unconditional`, `laptime_conditional_green`, `outcome`), plus `same_lap_peer_independence = True`.
- **14-Check Programmatic Leakage Framework (`backend/apex/models/leakage_audit_v3.py`)**: Assigns explicit ternary `PASSED | FAILED | NOT_VERIFIABLE` (missing metadata never silently passes), executes `CHECK-09` persistent `HoldoutAuditDB` inside `audit_no_leakage`, and blocks feature screening over quarantined races (`guard_no_audit_feature_screening`). Verified **14/14 PASSED** (`0` failed, `0` not verifiable) on BOTH the internal tournament dev split (`54/18/18` races) and the full `53,032`-row historical encounter corpus (`CSV: PASSED_14_CHECK_LEAKAGE_AUDIT`).
- **Chronological Partitioning & Quarantined Holdout**: `54` Train / `18` Validation & Calibration / `18` Internal Holdout Test (`90` development races) + **`10` Quarantined External Codex Audit Holdout races** (`2025-23` through `2026-08`; `4,960` overtake / `9,875` laptime / `11,551` outcome rows) with fail-closed empty-dev guards in `overtake_model.py`, `laptime_model.py`, and `outcome_model.py`. Every `.pkl` artifact embeds `dataset_sha256` and `codex_audit_holdout_sha256`.

## 2. Out-of-Sample Benchmark Performance (18 Internal Holdout Races)

| Task | Model ID | Stage | ROC-AUC | PR-AUC | Brier | ECE | MAE / RMSE / PI80 |
|---|---|---|---:|---:|---:|---:|---|
| `overtake_3laps` (`n=10,097`) | **`ovt-hgb-v1`** | **`OPERATIONAL`** | **0.8944** | **0.5413** | **0.0590** | **0.0263** | — |
| `overtake_3laps` | `ovt-ensemble-v1` | `SHADOW_CHALLENGER` | 0.8918 | 0.5373 | 0.0592 | 0.0309 | — |
| `overtake_3laps` | `ovt-rf-v1` | `VALIDATED` | 0.8895 | 0.5348 | 0.0603 | 0.0388 | — |
| `overtake_3laps` | `ovt-competing-risk-v1` | `VALIDATED` | 0.8682 | 0.4775 | 0.0640 | 0.0395 | — |
| `overtake_3laps` | `ovt-logreg-v1` | `VALIDATED` | 0.8644 | 0.4742 | 0.0637 | 0.0328 | — |
| `overtake_3laps` | `ovt-heuristic-gap-v1` | `BASELINE` | 0.8077 | 0.2683 | 0.1157 | 0.1718 | — |
| `overtake_3laps` | `ovt-baseline-rate-v1` | `BASELINE` | 0.5000 | 0.0913 | 0.0836 | 0.0241 | — |
| `next_lap_unconditional_ms` | **`lap-uncond-hgb-v1`** | **`OPERATIONAL`** | — | — | — | — | **1394.9 ms** / 5081.6 ms / 81.4% |
| `next_lap_unconditional_ms` | `lap-uncond-persistence-v1` | `BASELINE` | — | — | — | — | 1430.6 ms / 5459.6 ms / 77.8% |
| `next_lap_conditional_green_ms` | `lap-green-hgb-v1` | `CONDITIONAL_GREEN_ONLY` | — | — | — | — | 637.1 ms / 2744.1 ms / 80.4% |
| `next_lap_conditional_green_ms` | `lap-green-persistence-v1` | `BASELINE` | — | — | — | — | 667.1 ms / 2746.0 ms / 79.1% |
| `top10_finish` | **`out-hgb-v1`** | **`OPERATIONAL`** | **0.9300** | **0.9317** | **0.1014** | **0.0105** | — |
| `top10_finish` | `out-pos-baseline-v1` | `BASELINE` | 0.9140 | 0.9120 | 0.1135 | 0.0571 | — |

## 3. Regulation-Era Drift & Tamper-Evident Prospective Ledger

- `RegulationDriftMonitor` tracks Population Stability Index (PSI) between `2022–2025` dev races and `2026+` (`max PSI = 0.0438`, `STABLE`).
- `ProspectiveForecastLedger` records forecasts prior to horizon expiry with thread-safe `RLock + BEGIN IMMEDIATE` transactions, `contextlib.closing()` connection safety, SHA-256 hash chaining, Merkle inclusion proofs, and causal `outcome_ts_s >= forecast_ts_s` enforcement.
