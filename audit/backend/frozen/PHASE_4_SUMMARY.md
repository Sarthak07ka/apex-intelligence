# Phase 4 historical intelligence checkpoint

Phase 4 extends the backend investigation to Bahrain 2023, registers reproducible approximate corner anchors for Monaco and Bahrain, adds a pit-window study and deterministic strategy model, and reduces index size. Existing frontend source and API contracts are preserved.

## Acquisition and completeness

At one live verification checkpoint the Jolpica catalog contained 115 Grand Prix records, 2,344 results, 4,123 driver lap records and 170 pit records. The OpenF1 archive had 1,029 ready and 98 failed partitions, with 2,983,680 car rows, 3,104,910 location rows and 23,397 provider-labelled overtake rows. The export snapshots the counts again when packaged. These totals represent source rows rather than complete-season coverage.

At inspection, the 98 failed partitions were HTTP 404s: 92 starting-grid requests and six pit requests. The response alone does not tell whether the endpoint or that historical slice is unavailable. Bahrain 2023's OpenF1 pit endpoint returned 404. Its 50 Jolpica pit records were acquired and published as separate-source evidence, leaving the original OpenF1 status intact.

Bahrain has 721,300 car and 737,200 location observations across 20 drivers. Within observed race-control start and chequered-flag timestamps (15:03:38.500–16:37:31 UTC), the minimum contiguous temporal coverage across those drivers was 99.996% for car samples and 99.994% for location. The gap rule is `max(2 seconds, 5 × median interval)`. The figures measure temporal support, not correctness, on-track status or continuous green-flag running. Underlying partition quality is accessible through the new API.

The original OpenF1 worker was left running. A separate standalone Jolpica worker finished Bahrain 2023 lap and pit acquisition and then continued with the 2022 season. Fresh Jolpica requests share an eight-second minimum start interval and back off on HTTP 429, respecting Retry-After. Previously completed detail checkpoints are skipped. The 2022 public lap/pit backfill is possible without an AI session. Rich 2022 telemetry still needs an authorized feed. [Jolpica rate limits](https://github.com/jolpica/jolpica-f1/blob/main/docs/rate_limits.md)

## Circuit and event evidence

Monaco has 19 registered approximate anchors and Bahrain has 15. FIA numbering is independent of the provider coordinates. The marker service served 2022 source versions for both reference queries. Projections were checked on different drivers' race-day trajectories with maximum normalized along-line differences of about 0.24% for Monaco and 0.25% for Bahrain. This validates cross-lap agreement on the approximate anchors, with remaining calibration uncertainty. The artifacts include small-window entry, marker, minimum and exit speed proxies with a fixed subsequent distance where supported. They do not establish physical apex positions, surveyed geometry, validated pit boundaries or exposure-adjusted corner rates. [Registration methodology and references](research/TRACK_METHODOLOGY.md)

Bahrain reconstruction classified all 394 provider candidates. Seven sustained passes and six exclusions were independently adjudicated. The remaining candidates include opening-lap and neutralized changes, with 207 explicitly unresolved. Two report-backed incidents cover the Stroll–Alonso contact and Leclerc's retirement and VSC. The reviewed sample is purposive; race-wide precision, recall, and location accuracy remain unmeasured. [Event evidence and reproduction](research/EVENT_RECONSTRUCTION.md)

Six of seven Bahrain corroborated sustained attackers had younger estimated tyres. The selected cases have no failed-encounter comparison group and cannot separate tyre age from compound, traffic, driver or race context. A chronological, adjudicated opportunity cohort remains the prerequisite for prediction or estimates of conversion probabilities.

## Strategy research

The two-lap stop-window excess compares the stop lap plus the next lap with twice the median of nearby clean same-driver laps. Bahrain 2023 returned a median excess of 24.944 s (49 of 50 stops, observed interquartile range 23.992–32.234 s). Bahrain 2024 returned 24.229 s (43 of 43, range 23.679–25.034 s). The differing spread motivates stratifying by race phase and pit circumstances before fitting a net pit-loss model. These are observational proxies, with fuel, compound, traffic and neutralisation uncontrolled.

The strategy endpoint compares a user-specified pit window and linear tyre pace with staying out over the same horizon. It requires explicit assumptions and returns a simulated time delta. The current model does not fit weather, traffic, pit loss or championship outcome probabilities. Replay and strategy remain separate from observed results.

## Engineering verification and reproduction

Packed telemetry rows preserve decoded observation values and accept legacy object rows. Existing indexes remain readable. The Monaco comparison built a separate compact copy from the same cache, retaining the original database. Storage dropped from 437,788,672 to 283,942,912 bytes, a 35.1% reduction. Thirty warm local five-minute queries returned the same 1,122 car observations per query. Median query time was 2.70 ms for the legacy index and 2.61 ms for the packed index. This is a single-machine comparison. The catalog now closes SQLite connections on transaction exit.

From the repository root:

```sh
.venv/bin/python research/archive.py --wait-for-lock --streams
.venv/bin/python backend/app.py --ingest 2023 --round 1 --detail
.venv/bin/python -m research.session_index 2023 1
.venv/bin/python research/archive_quality.py 2023 1 --start 2023-03-05T15:03:38.500000Z --end 2023-03-05T16:37:31Z --publish
.venv/bin/python -m research.track_registration 2023-1 --fetch
.venv/bin/python -m research.track_registration 2024-8 --fetch
.venv/bin/python research/events.py --season 2023 --round 1 --session 7953
.venv/bin/python -m research.strategy 2023 1
.venv/bin/python -m research.strategy 2024 1
.venv/bin/python -W error::ResourceWarning -m unittest discover -s backend
.venv/bin/python -m unittest discover -s research/tests
```

Live HTTP smoke checks covered the legacy race endpoint, packed telemetry, replay roster, both layouts, Bahrain autopsy, quality, observational strategy, simulated output and invalid input. The export includes derived summaries and existing cleared samples. Raw source telemetry and index files remain local.

[Frontend handover and OpenAPI contract](frontend_contracts/README.md)
