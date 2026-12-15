# APEX analytical API v1

Existing endpoints remain available. The local backend exposes these additional read-only endpoints. Use IDs in `YYYY-round` form and race car numbers for drivers. Monaco 2024 is `2024-8`. Timestamps accept ISO 8601 with a timezone, responses use UTC, and windows include the start and exclude the end.

| Route | Parameters | Result |
| --- | --- | --- |
| `/api/v1/coverage` | None | Catalog and archive partition counts |
| `/api/v1/jobs` | None | Persistent Jolpica job records and logs. Separate acquisition processes are not presumed active |
| `/api/v1/races/{id}/coverage` | None | Race identity, per-channel/source counts, retained rows, first and last timestamps, per-driver maximum observed gap in microseconds and provenance |
| `/api/v1/races/{id}/telemetry` | driver, start, end, channel, limit, offset | Observed car or location samples, sorted by time |
| `/api/v1/races/{id}/timeline` | start, end, optional driver, channel, limit, offset | Observed source events. Defaults to race control |
| `/api/v1/races/{id}/state` | driver, at | Synchronized prior observations for one car, optional derived lap and tyre context |
| `/api/v1/races/{id}/replay` | at, optional driver | Synchronized snapshot for the acquired roster. Repeated requests at chosen times drive playback |
| `/api/v1/races/{id}/layout` | None | Versioned sampled Monaco trajectory and separately referenced corner numbering |
| `/api/v1/races/{id}/events` | None | Candidate overtake and incident investigation records, when the reconstruction artifact exists |

Telemetry defaults to `car_data`; select `location` for coordinates. Timeline supports `car_data`, `location`, `position`, `intervals`, `weather`, `race_control`, `laps`, `pit` and `overtakes`. Use at most 300 seconds per window. The default limit is 500 and maximum 2,000. Use `next_offset` unchanged to fetch the next page or stop when it is null. The stable ordering applies within an index version. `race.built_at` identifies the index version. Invalid parameters return 400. Unknown routes and unavailable artifacts return 404. An empty window is successful and does not establish that no historical event happened.

Speed uses km/h. Throttle is percent and brake is the provider activation channel. Gear is a source integer. Coordinates retain source units. Layout distances are along one sampled trajectory. `registered_corners` contains only linked coordinates supported by references. The current Monaco array is empty. Do not treat the reference trajectory as an FIA survey or infer corner assignments from the numbering list.

State is as of the requested time, with the observation's original timestamp and age. Maximum ages are 0.75 s for car and position coordinates, 5 s for timing intervals, and 120 s for leaderboard positions and weather. Leaderboard updates can be sparse. A null channel means no sufficiently recent observation. Lap context requires a recorded start and positive duration with the request inside that lap. Tyre estimates require exactly one covering stint. Source records are preserved under `observation`. This implementation does not interpolate across gaps or label stale observations as live data.

Provider overtake records are candidates. A reconstructed context is evidence for adjudication and does not establish a pass, location or cause. Confidence is channel-specific. A bounded observation can support a timing measurement without supporting event attribution. Unknown values are null.

Representative live queries from the local workspace:

```sh
curl 'http://localhost:8000/api/v1/races/2024-8/state?driver=44&at=2024-05-26T14:30:00Z'
curl 'http://localhost:8000/api/v1/races/2024-8/telemetry?driver=44&start=2024-05-26T14:30:00Z&end=2024-05-26T14:30:10Z&limit=10'
```

The first slice does not expose verified corner analytics, adjudicated pass rates or predictive models. Keep these UI states unavailable until an independently validated evidence set exists.

Use `/events/{event_id}` after the race path for one incident or overtake candidate. Append `/autopsy` for its reconstruction. IDs are opaque and scoped to their race. [OpenAPI request and error contracts](openapi.json)

## Phase 4 additions

The layout response retains the previous field names. Monaco and Bahrain now have approximate, provenance-linked anchors in `registered_corners`. Repeated projections of separate race-day trajectories check reproducibility. The marker versions are older than the investigated races. Treat marker positions and entry/exit speed windows as approximations and keep unsupported pit geometry null.

| Route | Input | Output |
| --- | --- | --- |
| `/api/v1/races/{id}/quality` | None | Published quality audit with UTC observation bounds, partition status, time support, gaps and provenance scope |
| `/api/v1/races/{id}/strategy` | None | Observed two-lap pit-window excess study, with inclusion counts, exclusions, quartiles and sample records |
| `/api/v1/races/{id}/simulate` | laps_remaining, old_age, pit_after, old_slope, new_slope, new_delta, pit_cost | Deterministic seconds relative to staying out. Negative favours the simulated pit option |

Simulation requires a 1–100 lap horizon and a starting age between 0 and 100 laps. `pit_after` is a comma-separated list of completed-lap counts relative to the scenario start (0 means pit immediately). The slopes are seconds per lap of tyre age, `new_delta` is the fresh-tyre intercept relative to the old tyre at zero age, and `pit_cost` is total seconds. No parameters are inferred silently. Invalid parameters return 400. Missing observed quality or strategy artifacts return 404 and database read errors return 503. Simulation assumptions and results are explicitly identified as scenario output. The observed pit study is descriptive and its quartiles are spread statistics, not confidence bounds.

## Research and processing extensions

- `GET /api/v1/processing` returns the local index worker heartbeat and saved per-race build outcomes. `recent_heartbeat` describes the recency of the last heartbeat. Existing archive coverage now includes this object as `archive.processing`. Manually built indexes can be usable without a worker build row.
- `GET /api/v1/races/{id}/encounters` returns descriptive close-following exposure in driver-seconds. Each driver has an eligible-time total and excluded-time breakdown. Threshold shares are null when unsupported and zero only when eligible time exists without threshold observations.
- `GET /api/v1/races/{id}/pace` returns locally built same-race teammate pairs and inference limits. Compare signed median differences and block resampling intervals within each reported cohort.
- Jeddah 2023 uses `2023-2`. Its layout artifact has a sampled line and FIA corner numbering; registered coordinates remain unavailable. The event route includes selected independent pass, pit-cycle and retirement evidence. Races indexed by the processing worker may support replay even when research artifacts return 404.

## Predictive research contracts

- `GET /api/v1/prediction/reports` lists report IDs and whether each local artifact exists.
- `GET /api/v1/prediction/reports/{report_id}` reads `close-gap`, `next-lap-pace` or `pit-cost`. An unbuilt report returns 404. Reports expose task-specific targets, chronological splits, comparator results, evaluation limitations and sample counts. Treat model coefficients and probability bins as evidence for review.
- The close-gap target uses reported numeric intervals with a 10-second horizon. Its units are seconds. Strategy targets are descriptive pit-window time proxies in seconds. These endpoints do not serve live forecasts, race win odds, causal strategy rankings or adjudicated pass probabilities.

## Catalog and event discovery

- `/api/v1/races` exposes the local race catalog and the presence of each analytical artifact, including the index separately from event review. `/api/v1/circuits` groups those races by source venue ID and lists each race that has a layout artifact. An observed venue does not establish which historical layout configuration was used. Both routes accept `season`, `circuit`, `limit`, and `offset`.
- `/api/v1/overtakes` and `/api/v1/incidents` expose locally reviewed artifacts with `race`, `classification`, `driver`, `limit`, and `offset` filters. Rows link to their existing race-scoped detail route. The list omits bulky autopsy windows. `coverage` lists consulted race artifacts, and `available: false` means no matching race artifact exists. A zero count in a reviewed artifact is bounded to that artifact.
- Catalog and event pagination default to 50 rows and accept up to 200. A null `next_offset` means the page sequence is exhausted. Invalid query values return 400.

- `GET /api/v1/races/{id}/pairs` is a diagnostic of inferred nearby-car identity coverage. Eligible and identified values count five-second driver bins, and require both fresh rank observations and consistent timing gaps for identity. A low support fraction warrants abstention from pair-level analysis.
- `GET /api/v1/prediction/reports/pace-regime` reads the phase-sensitive pace backtest with Monaco and Spain holdouts and a source timing overlap sensitivity check.
- `POST /api/v1/strategy/scenarios` accepts a JSON body of at most 4 KiB. It compares staying out with one-stop alternatives under assumed traffic and neutralisation. Draws are paired across alternatives, capped at 5,000, and repeatable with the same seed. Inputs and calibration status are returned. Fractions and quantiles apply only under the supplied assumptions. See [scenario semantics and example](../research/STRATEGY_SCENARIOS.md). The original deterministic GET endpoint remains available.

- `GET /api/v1/drivers?season=2024` and `/api/v1/constructors?season=2024` wrap the existing Grand Prix comparison statistics. See the response methodology for exclusions and limitations. Points totals exclude sprint points and championship adjustments.
- `GET /api/v1/races/{id}/stints?driver=44` returns observed compound and age at stint entry in laps. The optional driver parameter is a race car number. If a source row has unusable bounds, both returned lap bounds are null and `bounds_usable` is false. A positive range can still overlap another stint. Missing source coverage returns 404.
