# Phase II historical archive audit

The read-only audit reconciles 115 race-telemetry files in Antigravity's local source directory with 90 race partitions in the interactive workstation. The difference is the intentional exclusion of 2025 rounds 23–24 and all 23 rounds of 2026. The 25 excluded files were counted by canonical path. Their contents, outcomes and protected evaluations were outside this audit. The [official 2026 calendar](https://www.formula1.com/en/racing/2026) lists 23 rounds and records Bahrain at Sepang as round 16. The previous [read-only reconciliation](../reconciliation/READ_ONLY_RECONCILIATION.md) compared release calendar identities and dates without loading the sealed rows.

| Season | Source race files | Workstation races | Stored telemetry rows | Lap records | Trace-catalogue eligible laps | Race-specific layout registrations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022 | 22 | 22 | 18,497,818 | 23,577 | 23,495 | 22 |
| 2023 | 22 | 22 | 8,081,247 | 24,479 | 23,956 | 3 |
| 2024 | 24 | 24 | 8,267,184 | 26,629 | 26,125 | 3 |
| 2025 | 24 | 22 | 7,531,338 | 24,039 | 23,545 | 9 |
| 2026 | 23 | Outside scope | — | — | — | — |
| Total | 115 | 90 | 42,377,587 | 98,724 | 97,121 | 37 |

The 90 development race sessions have results, lap metadata, race-control records and weather records. Qualifying has metadata for all 90, results for 87, and no lap telemetry. The missing qualifying result keys are 2023 R02, 2025 R06 and 2025 R17. No practice, sprint or sprint qualifying telemetry files exist in either the inspected source tree or the isolated workstation. This means championship subtotals omit sprint results and analyses of non-race telemetry lack source evidence.

The 37 race-specific registrations comprise 22 FastF1 sampled lines and 15 MultiViewer geometry records. The snapshot records zero independently verified corner assignments. Missing registrations and inferred labels cannot establish comparable cross-season spatial performance.

## Channel quality and attribution

Of 98,724 numbered race-lap metadata records, 98,219 have a recognized tyre compound and 98,655 have at least one nonnegative timed position with stored `pos` or `car_pos` provenance. The latter counts presence only and excludes interpolated records. Sparse or conflicting positions can still be omitted by the replay API. The archived event records contain 10,632 detector encounters, 15,481 overtake or position-change records, and 951 incident records. Stored corner labels exist for 8,013 encounters, 3,560 position changes and 336 incidents. These are counts of recorded annotations. The archive provides no independent precision or location calibration denominator.

The median of race-partition median positive within-driver/lap stored sample intervals is 0.130 s in 2022 and 0.520 s in each of 2023–25. 2022 contains 9,112,922 rows labelled `car`, 9,384,022 labelled `pos`, and 874 labelled `interpolation`. This is consistent with the prior reconciliation's interleaved streams explanation. Finite stored channels can include aligned or interpolated values, so the reported row counts are not equivalent to independent direct measurements or equivalent effective sampling rates. The scoped scan found no duplicate finite time key within a driver/lap and flagged interval gaps longer than the workstation's 1.5-second trace threshold. Sorting by provider time measures sampling gaps and cannot establish the physical ingest order.

## OpenF1 pre-lap and post-lap attribution defect

OpenF1 telemetry ingestion previously used `searchsorted` and clipped out-of-range indices to the first or last available lap. Without lap metadata it attributed the entire stream to lap 1. This assigned pre-grid samples to lap 1, and kept assigning samples beyond the last measured lap. Across the development snapshot, 8,343,601 samples in 2023–25 have a negative provider session time. Negative timestamps can legitimately occur before the scheduled session clock origin. Their inclusion inside a racing-lap trace is the defect.

For 2025 Bahrain, Verstappen's stored lap-1 label covers 6,357 samples from −3,099.776 s to +333.397 s and 26.6 km of speed-integrated distance. Recorded lap metadata places that lap at 229.173 s with a 104.271 s duration. For the 2023 Italian Grand Prix, the same driver's lap-1 label covers 9,307 samples, starting at −3,535.558 s, while lap metadata starts it at 1,402.770 s. These traces exceeded the 3,000-row API catalogue limit and cannot be used as initially labelled.

The acquisition correction retains every downloaded telemetry row in the existing stored sample stream. It assigns a lap only within a window supported by a valid recorded start and positive duration, or a consecutive recorded next start. It uses half-open windows, respects a shorter recorded duration, and leaves unmatched, conflicting and unbounded samples unassigned. It applies to new processing. The audit artifacts describe the existing materialized files, and the source and protected archive were neither overwritten nor reacquired. Negative/pre-session rows remain available as source observations where an explicitly scoped workflow has a reason to show them.

The same acquisition path previously completed full jobs after a provider returned empty telemetry. A failed attempt now preserves any lap metadata already processed and records telemetry failure. A completed manifest entry cannot suppress a retry if its partition is missing. New acquisition receipts preserve driver and lap-attribution counts and drop the previously hardcoded sampling frequency.

## Reproduce and prioritize

Run from the repository root with Python dependencies installed. Use a new report path outside the isolated archive and source directories.

```bash
PYTHONPATH=backend python backend/scripts/audit_workstation_coverage.py /path/to/isolated-development-snapshot \
  --source-partitions /path/to/source/parquet/telemetry \
  --temporal --summary --output /tmp/apex-phase2-coverage.json
```

Remove `--summary` for the race/session matrix. Add `--lap-detail /tmp/apex-phase2-laps.jsonl` for allowed driver/lap channel counts. The diagnostic opens the isolated DuckDB in read-only mode, validates path containment, and checks race and session identity inside every Parquet query. Its [lightweight snapshot](phase2-coverage.json) keeps the aggregate evidence and manifest fingerprint in Git. The generated driver/lap file stays local.

1. Reprocess eligible OpenF1 races from provider observations or recover valid scoped windows at read time. Preserve source streams and evaluate chronological replay against measured lap starts and race-control anchors.
2. Investigate the three qualifying result gaps through an authorized result source. Acquire qualifying/sprint telemetry only as a separate identified partition, with source evidence and completion checks. Avoid reacquiring the 90 existing race partitions.
3. Establish additional version-matched circuit registrations and independently check corner labels before publishing comparative stability or location accuracy. Geometry derived from a sampled racing line has a lower scope.
4. Preserve the 25 protected partitions and the exposure records. Independent authority is required before any changed release of those observations.
