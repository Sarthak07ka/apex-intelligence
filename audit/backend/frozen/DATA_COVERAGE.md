# Data coverage
Machine-readable current calendar/results coverage is GET /api/coverage; SQLite is authoritative for successful ingestion, not calendar dates. A calendar registration does not imply a completed race or available result.

Research vertical slice: Monaco 2024, race, OpenF1 session 9523. 1,237 lap records, 43 stint records, 200 weather records, 122 race-control records, 20 driver records, 23 pit records; fastest-lap subset 299 location points and 285 car-data samples, Hamilton lap 63. All counts are measured artifact lengths. 21 stints pass the descriptive pace-trend filter. These records can include partial laps and timing gaps; count does not imply completeness.

Missing: surveyed boundaries, verified corner numbering, all-driver full-race telemetry, steward classifications, validated overtake/incident labels, causal tyre wear, circuit layout versioning, sprint coverage and predictive models. Most five-season research channels remain unacquired. 2026 source coverage must be measured from API responses rather than presumed complete.
