# Phase 3 archive integrity and process notes

Run from the project root:

```sh
.venv/bin/python research/archive_quality.py 2024 8
.venv/bin/python research/archive_quality.py 2024 8 --start 2024-05-26T13:00:00Z --end 2024-05-26T15:26:26Z
.venv/bin/python -m unittest discover -s research/tests -p 'test_archive.py'
```

Audit output is computed from a read-only manifest snapshot and existing cache files. Each partition retains the original checkpoint status and a separate cache state. The audit checks row counts and session and driver identities. A missing ready cache no longer bypasses acquisition on a future run. Missing paths are marked failed before retry, so an interrupted repair remains visible. A cache that exists with corrupted or substituted data is reported by the audit, but automatic checksum recovery is not implemented. Preserve the existing cache until the worker has finished.

The audit counts malformed timestamps, duplicates, median spacing, longest adjacent gap and coverage within optional timezone-aware bounds. Dense car and location streams sum sample intervals no greater than the larger of two seconds and five times the median interval. Position and interval records are sparse observations and do not receive a continuous coverage fraction. The example time window runs from the scheduled 13:00 UTC start to the observed leader chequered-flag message. It includes the red-flag stoppage and does not measure green-flag running, valid GPS fix quality, or laps completed.

The 2024 Monaco audit found 88 ready partitions and a provider 404 for starting grid. Across 20 drivers it reconciled 907,080 car records and 930,760 location records. It found no malformed or duplicate timestamps in those two channels. The longest adjacent gaps were 1.360 s and 1.281 s respectively. The raw rows span roughly 12:08–15:28 UTC and can include pre-race, pit-lane, parked and red-flag records.

The existing legacy worker was running during the audit and continued untouched. New archive runs atomically write `research/data/archive-worker.json` after obtaining the exclusive archive lock, with a 15-second heartbeat and terminal status. The heartbeat is unavailable for workers started before this change. A stale running heartbeat should be displayed as unknown or stale rather than claimed active. Terminal `completed` describes the process exit, independent of whether individual partitions failed. The archive diagnoses failure by cause and treats 404 as ambiguous between endpoint and historical coverage. It avoids retrying terminal HTTP statuses and respects valid rate limit delay hints.

The revised join uses source race date in UTC or the venue's reported local time, matches known Monaco and Bahrain venue identifiers, and checks provider country agreement. The [FIA 2024 calendar](https://www.fia.com/events/fia-formula-one-world-championship/season-2024/2024-fia-formula-one-world-championship-0) supports Monaco on May 26 and Las Vegas on November 23. Las Vegas OpenF1 UTC start is November 24. For the documented country exception, the [FIA Sepang preview](https://www.fia.com/news/f1-2026-bahrain-grand-prix-malaysia-preview) confirms Bahrain's 2026 event was held in Malaysia, despite the provider tagging the Kuala Lumpur session's country as Bahrain. The explicit correction is scoped to that session, circuit and date. A globally adjudicated venue identity table is still outstanding.
