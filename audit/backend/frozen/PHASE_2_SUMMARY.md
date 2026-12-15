# APEX Phase 2 handover

Coverage captured 2026-12-14T16:23:22+00:00. The source repository includes standalone SQLite schema exports and a small attributed Jolpica sample. OpenF1 raw samples are kept local pending redistribution review.

## Changes since Phase 1

Phase 2 adds a resumable OpenF1 archive by race, endpoint and driver. It matches completed Race sessions against the results catalog by date, validates response identity and records partition counts, retrieval provenance and errors. The API and Execution Observatory expose those checkpoints. Phase 2 also corrects the handling of lapped finishers, uses the event car number for driver-filtered research and shows source lap counts separately.

## Data acquired

The catalog has 115 races, 27 source circuit IDs, 2,344 result rows and 3,068 Jolpica driver lap timings. The OpenF1 archive has 241 ready partitions with 907,080 car samples, 930,760 location samples and 5,330 provider-labelled overtake rows. See [coverage.json](handover/coverage.json) for source-specific counts, including failed partitions.

## Research methods and status

- **Overtaking.** The archive holds 5,330 OpenF1 provider-labelled overtake rows. The Jolpica API separately exposes position changes. Independent event adjudication, precision and recall, and contributing-factor attribution remain pending.
- **Corner mapping.** The Monaco sample includes a 299-point trajectory for one lap. Surveyed geometry, official corner assignments by layout and validated map matching remain pending.
- **Incidents.** Monaco contains 122 race-control messages. The archive acquires race-control records, but there is no adjudicated incident database or validated incident classifier.
- **Tyres.** Filtered within-stint pace slopes are descriptive estimates. Fuel, traffic and track evolution can influence them.

## Validation carried forward

The previous handoff check executed nine backend tests and five research tests. All passed. A clean `npm ci` and the Vite production build succeeded, and the extracted backend responded to `/api/health`. This packaging pass did not repeat the comprehensive review.

## Standalone ingestion

Run from the extracted project directory on a supported local Python and Node installation.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
for season in 2022 2023 2024 2025 2026; do
  .venv/bin/python backend/app.py --ingest "$season" || break
done
.venv/bin/python backend/app.py --ingest 2024 --round 1 --detail
.venv/bin/python research/ingest_openf1.py
.venv/bin/python research/archive.py --season 2024 --round 8 --streams
.venv/bin/python research/archive.py
.venv/bin/python research/archive.py --streams
```

For 2022 detail backfill use `.venv/bin/python backend/app.py --ingest 2022 --detail`. A previous run was rate limited (HTTP 429). Restart after the provider allows requests again. Cached pages are reused. CLI status should be checked in output or via the jobs API. The representative exports are under `handover/samples/` and are included for inspection, outside the application's live data paths.

## Operational state

Ingestion runs independently on the workstation. Check the archive manifest or Execution Observatory for live state. The 2022 Jolpica run previously stopped on HTTP 429.

## Remaining limits

Five-season results coverage does not imply full five-season telemetry. OpenF1 public historical coverage starts in 2023 and the 2022 telemetry still needs an authorized source. The catalog date join needs independent calendar and venue reconciliation. Reliable pass and incident labels, versioned circuit layouts, validated strategy models and production-scale benchmarks are still required. Source terms are documented in `DATA_SOURCES.md`.
