# Independent adversarial audit — frozen committed backend

## Release verdict

HOLD for operational predictive or strategy decisions. The frozen implementation has demonstrable data-integrity defects and inadequate independent historical validation. No P0 defect was established in this bounded audit. This verdict applies to the committed checkpoint identified in BASELINE.json. Concurrent uncommitted work and the separate V4 mathematical package were excluded.

The evidence bundle contains a committed-source snapshot, SHA-256 hashes, online SQLite backups, copied predictive/event artifacts, measured coverage and a standalone adversarial suite. Model artifacts were copied separately from Git and their hashes establish the audited bytes, not their association with the source commit. Databases were backed up individually and are not a single cross-database transaction.

## Confirmed ranked corrections

### P1 — existing corrupted ready cache is silently trusted

Reference: frozen/research/archive.py lines 75–88.

Reproduce with test_ready_cache_corruption_must_trigger_revalidation. A ready manifest partition with an existing file containing invalid JSON returns its prior count without reading or validating the file. Expected behavior is content/hash/identity validation and an explicit invalid-cache state before reuse. Observed behavior preserves ready status and bypasses acquisition. This can overstate historical completeness and persist substituted or truncated observations. Minimal correction: validate expected hash, JSON schema, row count and session/driver identity before the ready fast path. Retain the corrupt payload for diagnosis. Regression: the supplied test must pass without expectedFailure. Downstream session indexing checks hashes, which mitigates analytical publication but does not repair this acquisition claim.

### P1 — conflicting duplicate timestamps produce order-dependent predictive features

Reference: frozen/research/predict_gap.py lines 31–47, and loading order at lines 85–88.

Reproduce with test_duplicate_conflicting_packet_must_abstain. Two rows at the same timestamp with gap 0.2 and 8 seconds are accepted, and bisect_right picks whichever was loaded last. Expected behavior is deterministic reconciliation or abstention on conflicting values. Observed behavior produces a feature and persistence state without conflict diagnostics. This can alter training, calibration and scored labels under insertion-order changes. Minimal correction: reconcile time-key duplicates before lookup and report dropped/conflicting rows per race. Regression: supplied conflicting duplicate test must pass without expectedFailure; add permutation invariance for features and targets.

### P2 — backtest scores condition on future measurable numeric outcomes

Reference: frozen/research/predict_gap.py lines 97–118.

Expected operational reporting counts all issued forecasts, future-unavailable outcomes and meaningful error bounds under censoring. Observed scoring drops future stale, missing and nonnumeric/lapped targets. This is documented, so it is not hidden leakage, but reported Brier and average precision describe a selected observable cohort. Promotions cannot generalize to all race decisions. Correction: retain issued row IDs and reasons, report censoring by driver/phase and perform bounded sensitivity on unobserved outcomes. Regression: perturb future missingness and verify issuance counts are stable while scored support changes explicitly.

### P2 — derived artifact ledger can disagree with available API data

Reference: frozen/research/derived_batch.py lines 63–75 and frozen/backend/analysis_api.py artifact reader.

A changed input whose rebuild raises an error updates the ledger to unavailable but leaves the old artifact on disk. The API loads by file existence without joining the ledger version. Expected behavior is an explicit older-version response or unavailable status for the requested current source state. Impact: downstream consumers can unknowingly combine current catalog coverage with earlier analyses. Correction: artifact envelopes should carry input hashes and API freshness status; retain prior valid outputs with explicit versions. Regression: publish a study, change its input and fail its rebuild, then assert the API exposes the old version and failed-current status.

## Historical coverage and corroboration assessment

The frozen catalog backup contains 115 race records at 27 source circuit IDs and 2,344 result records. The archive backup contains 4,114 ready and 142 failed partitions. Source-channel row counts are in COVERAGE.json. These counts establish stored checkpoints, not independently verified all-race completeness. Raw telemetry cache and analytical index databases were not duplicated, so this audit does not independently validate every cached hash or recompute all predictions from original observations.

Event records include named external sources and selected corroborations. They remain case-series evidence. Pit cycles, corrections, returned places, lapping, retirements and sparse updates prevent equating all provider candidates with overtakes. There is no completed representative independently reviewed positive/negative corpus in the frozen source. Report-derived location and timestamp linkage requires separate validation. Circuit coordinates are approximate provider anchors aligned to racing lines, with several layouts explicitly lacking anchors. Pit separation and surveyed entry/apex/exit geometry remain unestablished.

## Predictive evaluation integrity

Future-row perturbation passed for the tested close-gap feature function. Excessive observation gaps and timezone-naive timestamps were rejected. Unknown pit context produced abstention in track matching. These are narrow synthetic checks, not historical validation.

The model reports document chronology, simple benchmarks and research-only promotion. The earlier Monaco exploration means that race cannot establish pristine project-wide holdout independence. No immutable sealed holdout access log or complete data/model lineage was established. Unknown historical receipt latency also limits reconstructed as-of availability. Calibration under race-dependent missingness and changing regimes remains unproved.

Observed strategy cost proxies do not isolate counterfactual pit loss. The scenario simulator's supplied correlation, traffic and neutralisation assumptions lack historical calibration. Its reproducible seeded outputs do not establish real strategy probabilities. Unseen driver/team/circuit generalization, rare-incident prediction and operational authentication recovery were not independently validated in this pass.

## API, reliability and synthetic-data boundaries

Catalog/event routes distinguish unavailable artifacts from zero matching records. Stint bounds and freshness gates support abstention. The stale-artifact issue above remains. No silent synthetic historical fallback was established by the inspected paths. The fixture suite is explicitly synthetic and separate from copied historical reports.

Existing worker files and hashes do not prove current liveness at a later time. Heartbeat age must be interpreted at query time. Authentication-dependent live timing remains externally constrained. There was no live authentication, recovery or saturation test, nor a load/security certification.

## Reproduction and remaining audit coverage

Run from the workspace using an environment with existing project dependencies:

    outputs/apex/.venv/bin/python outputs/APEX_AUDIT/test_adversarial.py

Recorded result: six tests executed, four passed, two expected failures confirming defects. Expected failures are not successful corrections. See TEST_RESULTS.txt.

Further independently controlled tests are required for all trained targets' unseen-entity behavior, artifact tampering, crash-in-flight acquisition, HTTP schema drift, source-insertion permutations and complete race-grouped reruns. The requested full adversarial matrix is therefore only partially executed. Preserve this distinction when using this report.

No active backend files were modified. No Gemini or V4 module was integrated. Antigravity's active uncommitted files were not audited as a released checkpoint.
