# Focused critical audit — HOLD

Frozen source commit cb934bf8cf12b1465fcc618ec6d81cae831e6dc8. Timestamp and hashes are in BASELINE.json. The active Antigravity tree was untouched. This focused conclusion supersedes the original six-test audit's execution scope. The latest instruction deferred exhaustive integrated-backend checks.

## Future-outcome censoring severity

**P1 if used for unconditional probabilities or calibration claims. No P0 or direct future-feature leakage established.**

research/predict_gap.py:97–118 increments eligible_forecasts before future lookup. Appending x and y depends on future freshness and numeric, non-lapped outcomes. train at :186–210 fits and calibrates only those retained rows. The tested cutoff feature and issuance are unchanged by the immediate future packet, while selection changes the fitting, calibration and evaluation cohorts.

Reproduce temporal/test_temporal.py tests test_gap_future_missingness_keeps_issuance_but_changes_scored_training_cohort, test_lapped_future_label_is_censored_not_negative and test_censoring_can_create_apparently_perfect_calibration. In the latter example, a 0.01 forecast scored only against the retained zero label has Brier 0.0001; scoring the complete [0,1] pair yields 0.4901.

Expected: immutable issued decisions remain auditable with outcome status, exclusion reasons, support counts and an explicit target population. Observed: unscoreable row features are omitted from model arrays and per-issued decision records are not retained. Scientific impact: conditional scoreable-cohort calibration cannot justify unconditional live probabilities. The report already discloses conditional scoring and research-only use. Historical selection bias magnitude is unverified.

Minimal correction: retain every issued row and its as-of features, prediction, outcome state and censoring reason. Predeclare the conditional estimand or validate a censoring model. Report subgroup support and worst-case bounds. Do not convert missing labels into negatives. The isolated corrections include a tested Brier sensitivity bound helper.

## Ranked confirmed P1 corrections

| ID | Frozen source | Reproduction | Expected versus observed, impact and minimal correction |
| --- | --- | --- | --- |
| P1-01 | research/archive.py:75–88 | test_adversarial.py / test_ready_cache_corruption_must_trigger_revalidation | Corrupt ready cache should invalidate readiness. Existence alone retains counts. Validate hash, count and source identity before reuse. |
| P1-02 | research/processing.py:135–139 | ops/test_ops.py / test_ready_worker_rechecks_corrupt_output_index | Corrupt index should fail readiness. Ready ledger plus file existence skips validation. Validate SQLite integrity, race/roster/channel sets and output hash. |
| P1-03 | backend/analysis_api.py:91–104 | ops/test_ops.py / test_predictive_report_rejects_unverifiable_provenance | Forged status/version without input proof should fail. HTTP 200 returns arbitrary certainty. Require a validated publication envelope, producer commit, input hashes and promotion gate. |
| P1-04 | backend/analysis_api.py:75–78 | ops/test_ops.py / test_race_artifact_rejects_wrong_identity | Race artifact must match URL. Different embedded race succeeds. Validate identity and source linkage before serving. |
| P1-05 | backend/analysis_api.py:153–159 | interface/test_contracts.py / test_requested_index_race_identity_must_match_response | A Monaco URL must reject an index identifying Bahrain. Wrong identity succeeds with HTTP 200. Check index identity on every race route. |
| P1-06 | research/predict_gap.py:31–47,85–88 | test_adversarial.py / test_duplicate_conflicting_packet_must_abstain; temporal/test_temporal.py / test_conflicting_duplicate_gap_order_changes_prediction_input | Same-time conflicts should reconcile or abstain. Insertion order changes features. Require permutation-invariant conflict handling for features and targets. |
| P1-07 | research/events.py:115–137 | science/test_science.py / test_invalid_timestamp_cannot_get_corroborated_pass | Malformed UTC should be rejected. Prefix matching grants corroborated confidence. Validate parsed timestamp and reviewed source identity first. |
| P1-08 | research/events.py:123–137 | science/test_science.py / test_minute_report_must_not_verify_two_distinct_packets | One report action must not verify multiple distinct packets. Minute-wide matching does. Use exact adjudicated keys and episode deduplication. |
| P1-09 | backend/analysis_api.py:35–55 | interface/test_contracts.py / test_invalid_coordinate_observation_not_served_as_valid_source_value | Nonfinite coordinates should be invalid/unavailable. NaN is served under observed evidence. Validate finiteness and serialize strict JSON. |
| P1-10 | backend/analysis_api.py:46–66 | interface/test_state_semantics.py / test_prior_lap_context_must_not_depend_on_final_future_duration | Strict as-of lap context must not depend on eventual completion. Future duration changes earlier lap/tyre availability. Separate retrospective reconstruction from as-of availability. Predictive consumption of this endpoint was not established. |

Censoring above is P1-11 at the unconditional-use boundary. No P0 was established. These tests demonstrate reachable susceptibility and do not establish malicious edits or incorrect existing packets.

## Holdout and model integrity

Executed controls pass for chronological race-disjoint stored gap splits, pit-cost holdout isolation, replication overlap rejection and unseen-driver pace history separation. Unseen-circuit pit estimates fall back to the global baseline. Same-version coefficient tampering is accepted by the replication path; hashing arbitrary supplied bytes does not authenticate their producer. A sealed holdout-access ledger and historical receipt-time logs are absent.

Sparse samples and excessive gaps abstain in tested paths. Strategy controls verify seeded reproducibility, declared correlations and zero-noise deterministic equivalence. These tests do not validate real traffic, pit loss or strategy probabilities. The copied reports retain research-only promotion states.

## Historical evidence and limits

Both SQLite backups pass integrity_check, and every baseline file hash matches. The backup has 115 races, 27 venue IDs and 2,344 result rows. The manifest reports 4,114 ready/142 failed partitions, 30,321,794 car rows and 31,177,873 location rows. The original raw cache and full analytical databases were not frozen, so full source reconciliation and prediction recomputation are blocked. Counts are manifest evidence only.

The six copied event artifacts have selected-source corroborations, with many unresolved events. They cannot establish population precision or recall. Model and event artifacts were copied separately from Git; their link to the source checkpoint is unverified.

## Scope and reproduction

COMPLETION_MATRIX.json names executed controls, confirmed defects, exact blockers and explicitly deferred checks. PASS means only that named test passed. Expected failures reproduce desired-behavior violations and are not fixes. Observational tests may also pass while confirming unsafe behavior. No production readiness follows from synthetic tests.

Run run_audit.py with an environment containing NumPy, SciPy and certifi. Proposed corrections remain isolated and uninstalled. No Gemini modules were integrated. The original AUDIT_REPORT.md is retained as a historical record; this report governs the focused final verdict.
