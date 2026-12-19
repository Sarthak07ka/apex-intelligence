# Phase II predictive science and release controls

## Changes verified using synthetic fixtures

The historical backtester and the live stream processor both fail closed before loading predictive artifacts. The live processor previously trusted the historical SQLite label `OPERATIONAL` and could open a stale artifact without independent approval. The timing and observed encounter reducer still runs. The broad overview returns an empty operational-model list, and the broad predictive listing keeps the recorded `stage` for audit while withholding effective operational readiness. No forecast, model artifact or evaluation ledger was created, migrated or rewritten.

The next-lap dataset builder rejects outcomes across a gap. On the fixture with laps 1, 2, 3, 5 and 6, lap 3 cannot acquire lap 5 as its next-lap label. Laps 2 and 5 keep their genuine adjacent labels in both modes. This change is prospective for the builder and leaves all previously computed benchmarks and fitted models unchanged.

The observed scoring entry now validates the race identity against the development allowlist and atomically reserves a touch in the supplied persistent ledger before dispatching a metrics engine. Canonical race IDs preserve overlapping-set accounting. Missing ledgers, inconsistent identity, protected races and exhausted reservations return no metrics, baselines, calibration or model diagnostics. Denied reservations add no consumed touch. Historical exposure rows and the frozen cap of three remain intact. Synthetic evaluation retains its existing fixture path.

The legacy V4.1/V5 runner requires its preexisting custody ledger before it opens either data store. Reopening the ledger for a reservation also forbids creating a replacement. The runner now applies the explicit season and round allowlist to the development queries. A file in the expected location is not evidence of authentic custody or permission to rotate a holdout.

## Archived evidence versus open predictive questions

| Scope | What the archived evidence establishes | Next required evidence |
| --- | --- | --- |
| Three-lap passing baseline and multi-horizon research | One archived development binary comparison remains research-only. It has no matching frozen independent acceptance schema. | Independent on-track adjudication, common horizons and at-risk denominators, gap/persistence baselines, and race-grouped calibration. |
| Conditional and unconditional lap pace | The registry distinguishes these targets. Unconditional next-lap performance failed validation and used an exhausted development evaluation set. The conditional target is research only. | A new preregistered eligible period; candidate issuance cohort, explicit missing outcomes, observed per-feature availability, and predictive interval coverage by race. |
| Race outcomes and pit behaviour | The top-ten benchmark is developmental. Pit timing is a different target from the gain expected under an alternative strategy. | Timestamped state, complete result linkage, conditional distribution or hazard targets, decision-specific baselines, and held-apart race groups. |
| Tyre cliff and vehicle proxies | Archived developmental tyre coverage and accuracy tests are different quantities. Archived coverages cannot supply a live interval or certify cliff detection. Physics proxies come from a single development lap. | Preregistered change-point outcomes and explicit assessment of confounders and sensitivity; externally observed data or validated proxy evidence. |
| Prospective validation | The offline preflight contract and synthetic tests establish chronology/identity handling. The independently witnessed sample count is unavailable. | Approved issuer, reproducible feature and artifact provenance, authentic external receipts, frozen target resolution and an eligible live evaluation period. |

## Confirmed scope and validation defects

| Priority | Code path | Technical consequence and required remediation |
| --- | --- | --- |
| P1 | `apex/models/features.py:209–278` and `scripts/export_development_predictions.py:51–68,144` | The three-lap label starts at zero and stays zero when a pair's horizon is right-censored. The binary exporter sends these zeros to training and Brier scoring. Unknown follow-up can therefore look like a known non-pass. Register an as-of eligible cohort and explicit pass, competing event, complete non-pass and censored outcomes. The pass cumulative-incidence target can count genuine competing terminal events as no pass, while right-censoring requires defensible survival-aware evaluation and sensitivity bounds. Simple post-hoc exclusion would change the evaluation population. |
| P1 | `scripts/export_development_predictions.py:87–104` | The legacy export puts the lap number into `forecast_ts_s`, adds one to construct `outcome_ts_s`, and assigns the same index to feature computation. These values establish ordinal label order only. They cannot attest to elapsed seconds or when source features were available. Bind real cutoff and observation clocks, preserve missingness and use separately named lap ordinal fields. The local provider string alone is insufficient independent source verification. |
| P1 | `apex/models/features.py:329–351` | A scored lap-time table still requires a recorded future duration, and the explicitly conditional green-flag method additionally selects on future realized track status. Missing durations and non-green laps are meaningful population boundaries. Release evidence must enumerate all as-of eligible issuance points and report attrition and conditional coverage separately. |
| P1 | `apex/live/stream_processor.py:319–339,427–451` | The dormant live scoring path follows the leading lap counter and one later position snapshot. That does not establish a pair's first pass within its horizon. It also stores a fixed probability offset as a putative interval. Keep issuance disabled until pair-specific event, interruption and uncertainty policies are independently validated. |
| P1 | `apex/validation/model_evaluators.py` and the existing observed export scripts | The new observed scoring entry stops scores and diagnostics before an invalid or exhausted reservation. Older callers may already have opened or fitted the supplied data by that point. Introduce a custody-controlled reservation before those callers open the rows, bind the reserved race groups to the exact source split, and pass it to the scorer without consuming a second touch. Archived evidence routes read the curated report and do not invoke scoring. |
| P1 | [Reconciliation findings](../reconciliation/READ_ONLY_RECONCILIATION.md) | The development cap was exceeded and the historical V5 ledger is missing. The original blind holdout status cannot be restored by rebuilding the dataset or creating a replacement ledger. Register any future independent evaluation separately and preserve prior exposure evidence. |

Read-only aggregate inspection verified four recorded next-lap development touches for the 11-race set, above its cap of three. The tracked tournament ledger contains four rows. The ledgers do not establish that these are independent or additive exposures. The V5 development ledger configured by the validation script is absent from both checked registries. The current archived comparison remains visible with its release classification. The fixes above do not certify those historical results.

## Prospective receipt preflight

`apex.validation.phase2_prospective` provides a deterministic contract for a registered binary target. A forecast receipt binds the study, stream, subject, horizon, model version and artifact digest, source manifest, feature event and arrival times, probability or abstention, and optional interval. The information cutoff cannot follow issuance. Its canonical digest allows a separately authenticated witness to bind the exact issued receipt. Follow-up checks require compatible clocks and the registered forecast, target, horizon, stream and subject.

A record in `LIVE` mode passes only a chronology precheck. The pure function does not retrieve or authenticate the witness and is not an operational approval mechanism. A matched observed result can be a scoring candidate for a separate approved evaluator. Pending, censored, replay, synthetic and abstained records never qualify as prospective binary scoring candidates. The caller also needs an independently governed time source, target-clock verification and outcome resolver, durable witness access, immutable receipts and independent acceptance against declared baselines. The append-only ledger implementations already in the source remain isolated from this workflow.

Run the isolated fixture suite from the repository root.

```bash
APEX_DATA_DIR=/tmp/apex-phase2-science-tests PYTHONPATH=backend \
  python -m pytest backend/tests/test_phase2_scientific_guardrails.py -q
```

The targeted suite includes fit-free fixtures for fail-closed forecasting, gap-safe labels, chronology, receipt linkage, censoring and observed scoring denial. An exhausted fixture leaves its temporary ledger byte-identical and never dispatches scoring. No new observed predictive performance, evaluation exposure, or independently accepted prospective sample was produced.
