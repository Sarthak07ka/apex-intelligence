# Phase 3 Monaco investigation checkpoint

Phase 3 adds a race-scoped analytical index, bounded telemetry and replay endpoints, archive integrity checks, a Monaco layout registry, and event investigation artifacts. The existing UI and Phase 2 API are preserved. The Execution Observatory displays the archive heartbeat when a new worker supplies one.

## Coverage and source integrity

The catalog held 115 races at 27 source venue IDs, 2,344 results, 3,068 Jolpica driver lap timings and 101 pit stops. One live OpenF1 checkpoint recorded 901 ready and 98 failed partitions across the archive, with 1,695,128 car rows and 1,770,089 location rows. These are moving acquisition totals. The export includes a fresh aggregate snapshot.

The Monaco race index verified cache hashes, row counts, session and driver identity before indexing 907,080 car observations and 930,760 location observations for 20 drivers. It also indexed 1,237 source lap records, 23,976 interval observations and 127 position updates. The longest adjacent car and location gaps were 1.360 s and 1.281 s. Interval and leaderboard gaps were substantially longer. The channels include pre-race and red-flag samples. Dense source coverage does not establish continuous competitive running. The provider returned 404 for the Monaco starting grid endpoint.

Processing uses an indexed SQLite file per race, populated one cache partition at a time from a manifest snapshot. Publication is atomic. The local Monaco index occupied approximately 418 MiB and is excluded from the portable export. This design supports bounded local queries; columnar projection and compression become useful before indexing the entire archive.

## Reconstruction and findings

Of 47 Monaco provider-labelled candidates, 22 were opening-lap changes, nine were neutralized changes, seven were potential pit-cycle changes, one was a collision-related exchange, five remained unresolved, and three were independently corroborated as on-track passes. The three corroborated passes were Bottas on Sargeant, Stroll on Zhou, and Stroll on Sargeant. Case matching relies on driver pair, timing and position context. Exact provider event timestamps remain estimates. [Formula 1 race report](https://www.formula1.com/en/latest/article/leclerc-clinches-long-awaited-home-win-in-monaco-ahead-of-piastri-and-sainz.4EmeQeb2P27aS8yGIVMOEO)

FIA reporting supports three distinct opening-lap cases involving Sainz and Piastri, Pérez and the two Haas cars, and Ocon and Gasly. Race control messages are attached to these case records. Unverified coordinates and exact timestamps remain null. This hand-curated Monaco sample does not establish a generic historical incident classifier. [FIA race report](https://www.fia.com/news/f1-leclerc-takes-emotional-home-win-monaco-ahead-piastri-and-sainz)

The three corroborated attackers were estimated to have tyres 14, 47 and 48 laps younger than their defenders at lap start. This is a descriptive case series selected from the race report. Fuel effects, compound, traffic and survivor selection remain uncontrolled. A matched set of failed encounters is required to estimate any effect of tyre age.

The layout registry pairs 299 observed trajectory points with an authoritative reference for the 19 Monaco corner numbers. Track projection checks residual distance, ambiguity and independent pit status. Official corner coordinate assignments and pit lane geometry remain unavailable. No corner rates are reported without verified assignments and denominators. See [track methodology](research/TRACK_METHODOLOGY.md).

## Reproduce and validate

From the repository root, using the existing virtual environment and retained Monaco caches:

```sh
.venv/bin/python research/archive_quality.py 2024 8
.venv/bin/python -m research.session_index 2024 8
.venv/bin/python -m research.track
.venv/bin/python research/events.py
.venv/bin/python -m unittest discover -s backend
.venv/bin/python -m unittest discover -s research/tests
.venv/bin/python backend/app.py --port 8000
```

If caches must be rebuilt, run the Monaco OpenF1 legacy slice and archive acquisition as documented in [Phase 2](PHASE_2.md). The research scripts above process retained data independently. The original backfill worker was observed progressing and was left running. It predates persistent heartbeat support; the UI cannot infer its liveness from archived counts.

HTTP smoke tests exercised coverage, telemetry pagination, bounded state, roster replay, layout, event autopsy and 400/404 handling. In 20 sequential warm localhost requests per endpoint, median latency was about 0.6 ms for a 10-second single-driver telemetry window and 1.8 ms for a 20-driver snapshot. The measurements cover one local race, without concurrency, browser rendering, or cold-cache guarantees.

[Frontend contracts and reproduction examples](frontend_contracts/README.md) · [Acquisition diagnostics](PHASE_3_ARCHIVE.md)

## Remaining acceptance gates

Calibrate numbered corner boundaries against independent references and cross-check assignments using different drivers and laps. Gather independent positive and negative events before measuring pass precision or recall. Extend incident classification beyond the three corroborated Monaco cases and establish explicit deduplication evidence across source types. Derive denominators from validated trajectories before publishing corner-level opportunity or incident rates. A predictive baseline requires enough labelled races for chronological validation. Bahrain is an expansion candidate once its stream backfill and methodology validation are complete.
