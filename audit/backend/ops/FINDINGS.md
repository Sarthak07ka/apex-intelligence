# Operational and provenance audit

All tests import frozen source with bytecode disabled and use isolated synthetic files or stubbed network responses. No active backend or acquisition process was changed. Tests do not establish historical correctness or production authentication.

13 tests executed, nine ordinary passes and four expected failures. Expected failures reproduce confirmed defects and must not be counted as corrections. Reproduce with `PYTHONDONTWRITEBYTECODE=1 outputs/apex/.venv/bin/python outputs/APEX_AUDIT/ops/test_ops.py`.

## OPS-01 | P1 | corrupted ready index remains advertised as ready

Frozen source `research/processing.py:135–139`.

`test_ready_worker_rechecks_corrupt_output_index` seeds a ready ledger with the unchanged source fingerprint and a corrupted output file. Expected behavior revalidates output or changes readiness to failed. Observed behavior skips the race solely because the target file exists. Analytical replay then fails while worker status remains ready. Minimal correction is SQLite quick_check, required schema/identity/partition checks and an output hash validated before adopting a ledger hit. The supplied regression assertion fails against the frozen implementation.

## OPS-02 | P2 | empty partition table accepted as a usable index

Frozen source `research/processing.py:69–77`.

`test_worker_rejects_missing_dense_table_rows` creates a valid SQLite file with an empty partitions table. Expected `index_usable=False`; observed True because there are no non-ready dense rows. The predicate does not establish expected roster coverage or even presence of required channels. Correction requires a roster and explicit expected dense driver/channel set plus integrity check. Standalone misuse is confirmed; the ordinary builder adds additional checks, so no historical false publication is claimed.

## OPS-03 | P1 | predictive report endpoint accepts unverified model provenance and certainty

Frozen source `backend/analysis_api.py:91–104`.

`test_predictive_report_rejects_unverifiable_provenance` writes a syntactically valid model report with `version=forged`, `status=approved` and no source/fit integrity envelope to the expected filename. Expected 4xx/503 or explicit unverifiable status; observed 200 with arbitrary contents. Report discovery also treats file existence as availability. This is an integrity boundary failure, not evidence that an existing report was maliciously altered. Correction requires a validated model/report schema, expected model ID/version, producer commit hash, dataset fingerprints and promotion gate. Consumers must receive a verified status or explicit unverified envelope. Regression supplied.

## OPS-04 | P1 | race-scoped artifact route serves a different race identity

Frozen source `backend/analysis_api.py:75–78`.

`test_race_artifact_rejects_wrong_identity` puts 2023 round 1 event content at the 2024 round 8 artifact filename. Expected identity rejection; observed successful response. This can mix races, event evidence and provenance through a simple stale or mispublished filename. Correct with schema and embedded season/round validation before response, publication manifests and source digest linkage. Regression supplied.

## Passing narrow checks

- 401 and 403 fail closed without retry, avoiding unauthorized fallback (`ingest_openf1.py:26–28`).
- 429 honors a 20-second Retry-After in stubbed requests. Advice above 120 seconds returns the error without premature retry (`:29–44`).
- A transient connection error retries and then uses its downloaded cache. No synthetic response is generated (`:45–47`).
- The index loader detects content hash mismatch and row-count mismatch (`session_index.py:63–78`). This mitigates source acquisition's ready-cache fast-path defect, but does not validate the readiness claim itself.
- Missing predictive artifacts explicitly return 404 with available false. Malformed JSON raises rather than returning fabricated historical data.
- Stale heartbeat becomes stale_or_unknown. The direct legacy health handler preserves its response shape. Neither test proves live process health.

## Completion matrix

| Category | Status | Evidence / blocker |
| --- | --- | --- |
| Corrupted cache and invalid readiness | CONFIRMED DEFECT | Original audit corruption test plus OPS-01/OPS-02 |
| Stale model artifacts and dataset provenance | CONFIRMED DEFECT | OPS-03/OPS-04 |
| Partial network failure resumability | PASS | Stubbed transient failure, retry and cache reuse |
| Rate-limit recovery | PASS | 429 timing and excessive advisory tests |
| Live authentication/reconnection | BLOCKED | 401/403 fail-closed and transport recovery executed; production credentialed F1 transport absent. To resolve, supply an authorized test account and provider-supported sandbox/replay transport, then test expiry, refresh, disconnect and replay offset under controlled conditions. Do not disclose credentials in report. |
| API backward compatibility | PASS | Legacy health path and missing-report contract narrowly executed |
| API provenance certainty | CONFIRMED DEFECT | OPS-03/OPS-04 |
| Autonomous worker readiness recovery | CONFIRMED DEFECT | OPS-01/OPS-02 |
| Silent synthetic fallback | PASS | Missing/malformed artifact and authentication tests fail explicitly; inspected paths only |
| Historical full-source corruption scan | BLOCKED | Frozen artifact bundle does not contain raw cache or analytical telemetry indexes. Require immutable permitted copies, manifest linkage and retained source files to recompute every partition. |

No operational security certification, authorization grant, live credential test or full production load test is claimed.
