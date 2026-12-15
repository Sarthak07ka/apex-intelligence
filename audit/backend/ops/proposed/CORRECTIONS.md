# Minimal proposed corrections for implementation review

These recommendations were not applied to the frozen or active backend.

1. Before a worker skips a ready output, compare the stored output digest and run SQLite quick_check. Verify its identity against source race/session and its dense coverage against the roster. A failure must invalidate current readiness while retaining the previous bytes for diagnosis.
2. Replace `count(nonready)==0` with an explicit complete expected set of `(endpoint,driver)` pairs and integrity validation. Empty tables must fail.
3. Publish analytical and predictive artifacts with envelopes containing schema version, producer commit, immutable input fingerprints, model version, generated timestamp, scientific validation state and content hash. The API must validate this envelope and embedded race identity before serving it.
4. The acquisition ready-cache fast path must validate expected content hashes and count/identity before declaring ready. Cache metadata and raw file publication should be atomic as a unit, or the state machine should expose a recoverable intermediate state.

The corresponding desired-behavior assertions in test_ops.py are marked expectedFailure only to preserve a runnable adversarial test suite against this frozen version. Remove that decorator when verifying a correction.
