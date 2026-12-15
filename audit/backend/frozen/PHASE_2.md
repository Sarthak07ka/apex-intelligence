# Phase 2 research archive

The Jolpica catalog contains 115 race classifications, 27 distinct source circuit IDs and 2,344 result rows across 2022–2026. Circuit IDs identify venues in the catalog and do not establish historical layout versions. The original Monaco research view remains available.

`research/archive.py` discovers completed OpenF1 Race sessions and joins them to catalog dates. Ambiguous dates are skipped. It stores source payloads in the existing hashed cache and records per-race and per-driver checkpoints in `research/data/archive.sqlite`. Each checkpoint records the source URL and cache hash when available. Empty responses and errors have separate states. Race-length streams are processed one driver at a time. Completed checkpoints assume the corresponding cache is retained.

```sh
.venv/bin/python research/archive.py --season 2024 --round 8 --streams
.venv/bin/python research/archive.py --wait-for-lock
.venv/bin/python research/archive.py --wait-for-lock --streams
.venv/bin/python backend/app.py --ingest 2022 --detail
```

The first Monaco pass saved 1,237 lap records, 43 stints, 200 weather observations, 122 race control messages and 47 provider-labelled overtake records. During initial verification two car telemetry partitions held 90,708 rows and three location partitions held 139,614 rows. These are snapshots of a running job, with no claim of full session coverage. The provider returned HTTP 404 for Monaco starting grid. Keep provider overtake labels separate from adjudicated ground truth.

The execution dashboard reads `GET /api/archive` for real checkpoint counts and timestamps. Raw rows stay off the web response. The manifest and cache are local data and stay out of Git. If removing cache data, also reset its matching manifest entries before resuming.

The OpenF1 archive covers the public historical endpoint range starting in 2023. The 2022 job extends Jolpica lap and pit coverage. The authenticated FastF1 feed remains the outstanding dependency for 2022 source telemetry. No credentials were supplied. [OpenF1 source documentation](https://openf1.org/docs/)

Remaining research gates in priority order

1. Reconcile session matches with venue and official calendar, add channel-level time coverage and test missing and truncated source responses before claiming full backfill.
2. Acquire licensed layout references by season and validate track alignment, corner numbering and pit-lane separation against independent data.
3. Build a manually adjudicated pass and incident dataset, then quantify precision and recall. Exclude pit exchanges, lapping and neutralized laps.
4. Attribute contributing factors only once timing, location and car channels can be synchronized and reference events have known uncertainty.
5. Extend stint, race strategy and predictive modelling with fuel and traffic controls, held-out races and baseline comparisons.
