# Gemini Integration Architecture & V4.1 / V5 Integration Instructions

## 1. Current Unified State (Gemini V2 & V3 Remediated)

Original Gemini V2 (`APEX_GEMINI_INCOMPLETE_CHECKPOINT_V2.zip`) and Gemini V3 (`APEX_GEMINI_V3_ASSURANCE_PATCH.zip`) algorithms were benchmarked against native Antigravity modules, patched for all 20 P0 audit defects (#1–#20), and integrated behind modular interfaces in `backend/apex/`:

| Domain | Adopted Implementation | Location | Audit Remediation Applied |
|---|---|---|---|
| **Offline Circuit Map Matching** | Continuous-projection Viterbi `HMMCircuitMapMatcher` + `HeadingAwareGreedyMatcher` baseline | `backend/apex/v2_interfaces.py`, `backend/apex/processing/map_matching.py` | Spike-immune heading estimation; Huber distance cap; explicit `RETROSPECTIVE_VITERBI_RECONSTRUCTION` mode tag |
| **Live Online Map Matching** | Strictly causal forward-filtering `CausalOnlineHMMMapMatcher` | `backend/apex/v2_interfaces.py`, `backend/apex/live/stream_processor.py` | P0 #18: Zero access to `t+1..N` telemetry observations; coasts prior on missing frames |
| **Opportunity-Origin Detection** | `ObservationBasedOriginDetector` | `backend/apex/processing/origin_detector.py`, `backend/apex/processing/overtakes.py` | P0 #16: Eliminates circular preceding-corner attribution; incomplete upstream telemetry yields `UNRESOLVED_INSUFFICIENT_TELEMETRY`; `confidence_is_calibrated = False` |
| **Cross-Corner Network Lift** | `compute_cross_fitted_network_lift` | `backend/apex/processing/origin_detector.py` | P0 #15: Race-grouped `GroupKFold` (no random intra-race shuffling), strictly pre-resolution entry features, race-cluster-robust SEs |
| **Competing-Risk Encounter Survival** | `CompetingRiskEncounterModel` | `backend/apex/v2_interfaces.py`, `backend/apex/models/features.py` | P0 #13 & #14: Fixes horizon truncation (`duration_steps > max_steps -> y=0, w=1/G(T)`); exact IPCW Brier & weighted ECE |
| **Hierarchical Empirical Bayes** | `HierarchicalDriverCircuitModel` (DerSimonian-Laird) | `backend/apex/v2_interfaces.py` | Closed-form $\tau^2_{\mathrm{DL}}$ heterogeneity & shrunk posterior intervals |
| **Dynamic Sequential Bayes** | `DynamicBayesianOvertakeUpdater` (AR(1) ESS + conflict tempering) | `backend/apex/v2_interfaces.py` | Accounts for effective sample size under autocorrelated laps |
| **Era Transfer & Drift** | `RegulationTransferAdapter` + `RegulationDriftMonitor` | `backend/apex/v2_interfaces.py`, `backend/apex/regulations.py` | Kish ESS weighting; 2026 Art. B8.2.2+B8.2.3 & 2027+ FIA PU allocations |
| **14-Check Anti-Leakage Engine** | `audit_no_leakage` + `HoldoutAuditDB` | `backend/apex/models/leakage_audit_v3.py` | P0 #10, #11, #20: `PASSED / FAILED / NOT_VERIFIABLE` ternary status; integrated `CHECK-09`; forbids screening on quarantined holdout races |
| **Shadow Governance Gate** | `evaluate_shadow_promotion_gate` | `backend/apex/v2_interfaces.py` | P0 #17: Race/encounter cluster-block bootstrap & cluster Wilcoxon (refuses i.i.d. resampling) |
| **Tamper-Evident Forecast Ledger** | `ProspectiveForecastLedger` + `StandaloneSQLiteAdapter` | `backend/apex/live/prospective_ledger.py` | P0 #19: `contextlib.closing` (0 ResourceWarning), `RLock + BEGIN IMMEDIATE`, Merkle inclusion proofs, causal `outcome_ts_s >= forecast_ts_s` check |
| **Strategy Simulation** | Persistent Markov SC (`p=0.72`), CRN, CVaR90 + MCSE, Adaptive Trees | `backend/apex/simulation/strategy_engine.py` | Coupled pit-discount & lap scaling under Safety Car regime |

**Strict Boundary on Gemini V4**: Per project directive, **original Gemini V4 research modules have NOT been integrated** and remain excluded from this repository until the corrected **Gemini V4.1 mathematical patch** is delivered and independently audited.

---

## 2. Priority 3 Versioned Integration Contracts

All future V4.1 and V5 modules MUST conform to `CONTRACT_SCHEMA_VERSION = "2026.12.v3-prep"` defined in [`backend/apex/contracts.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/backend/apex/contracts.py) and queryable live at `GET /api/v1/contracts`:

1. **`PredictionEnvelope`** (mandatory on every output):
   - `contract_version`: `"2026.12.v3-prep"`
   - `model_version`: immutable identifier + artifact SHA-256 link
   - `as_of_timestamp`: UTC ISO timestamp or causal simulation lap timestamp (`<= forecast horizon`)
   - `confidence` + `confidence_is_calibrated`: never mark heuristic scores as calibrated without verified ECE + holdout calibration
   - `uncertainty_low` / `uncertainty_high` / `uncertainty_metric`: race-cluster or simulation MC uncertainty
   - `provenance`: one of `OBSERVED | DERIVED | INTERPOLATED | STATISTICAL_ESTIMATE | PREDICTION | SIMULATION | HYPOTHETICAL_SCENARIO_INPUT | HISTORICAL_EMULATION | UNAVAILABLE`
   - `coverage`: `FULLY_SUPPORTED | PARTIALLY_SUPPORTED | EXPERIMENTAL | UNAVAILABLE`
   - `abstained` + `abstention_reason`: mandatory explicit abstention when minimum evidence or telemetry completeness fails

2. **8 Versioned Domain Contracts**:
   - `PredictiveIntelligenceContract`
   - `OvertakeAutopsyContract`
   - `CircuitIntelligenceContract`
   - `StrategySimulationContract`
   - `TyreDriverResearchContract`
   - `CounterfactualAnalysisContract` (`is_observed_fact: bool = False`)
   - `ChampionshipForecastContract`
   - `AutonomousDiscoveryContract` (`target_module_generation`: `"GEMINI_V4_1" | "GEMINI_V5"`, `multiple_testing_method: "BH_FDR_AND_HOLM"`)

---

## 3. Step-by-Step Instructions for Integrating Gemini V4.1 and V5

When the Gemini V4.1 mathematical patch (and subsequently V5) arrives:

### Step 1 — Staging & Independent Inspection (DO NOT directly copy into `backend/`)
1. Extract the incoming archive into `scratch/gemini_v4_1/` (outside `backend/`).
2. Inspect its changelog/audit docs to confirm the V4 mathematical defects are explicitly patched and inspect every test file.
3. Run the supplied standalone unit tests inside `.venv/bin/pytest` in an isolated temporary directory first.

### Step 2 — Mandatory Mathematical & Leakage Conformance Gate
Before integrating any module into `backend/apex/`:
1. Run `PYTHONPATH=backend .venv/bin/python backend/scripts/conformance_runner.py` and verify `all_reference_checks_passed: true`.
2. Export real historical encounter samples (`data/`) and verify all 14 checks in `backend/apex/models/leakage_audit_v3.py` (`strict_require_all_14=True`) pass with zero `FAILED` or silent `NOT_VERIFIABLE` checks.
3. Verify zero overlap or tuning on the 10 quarantined Codex audit holdout races (`registry/codex_audit_holdout.json`: `2025-23..2026-08`).
4. For any multiple-testing discovery module (V4.1 `AutonomousDiscoveryContract`), verify BH FDR (`q_value_bh`) and Holm-Bonferroni adjustments use **race-cluster-adjusted p-values** rather than inflated observation-level pseudoreplication, and require non-circular pre-event conditioning.

### Step 3 — Slot Registration & Adapter Wrapping
1. Wrap the validated V4.1/V5 estimator or research engine so it returns the matching Pydantic contract + `PredictionEnvelope` from `backend/apex/contracts.py`.
2. Register the validated class in `v2_registry` (`backend/apex/v2_interfaces.py`) under its explicit domain slot (e.g., `autonomous_discovery`, `tyre_degradation_v41`, `counterfactual_v5`) without breaking existing FASTAPI route schemas (`/api/v1/*`) used by `frontend/`.
3. Preserve all `NaN` missingness guards in telemetry (`backend/apex/acquisition/*`, `backend/apex/processing/telemetry.py`) and ensure online streaming modules strictly use causal forward-only estimation (`CausalOnlineHMMMapMatcher`, never `HMMCircuitMapMatcher` Viterbi).

### Step 4 — Verification Before Promotion
1. Add regression tests inside `backend/tests/` verifying fail-closed behavior on missing metadata and quarantined holdout exclusion.
2. Execute the **entire isolated test suite**:
   ```bash
   PYTHONPATH=backend .venv/bin/pytest -v
   ```
   and confirm `test_isolation_guard.py` confirms **0 byte mutations** across `data/*.db`, `data/*.duckdb`, `data/parquet/**`, `data/models/*.pkl`, and `registry/*.json`.
3. Rebuild frontend compatibility (`cd frontend && npm run build && npm test`).
4. Update `registry/integration_records.json` and promote only models/studies passing pre-established gates without lowering thresholds.
