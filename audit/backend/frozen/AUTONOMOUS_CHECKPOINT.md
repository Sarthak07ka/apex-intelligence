# Incomplete checkpoint | historical expansion and research

The completion gate is open. The [machine-readable completion registry](frontend_contracts/completion_registry.json) reviews all 44 sections of the original brief and the additional phase gates. Preserve its distinction between source coverage, selective corroboration, validated functionality, and externally blocked requirements.

## Operational state

At one verified snapshot, the catalog held 115 races, 2,344 results, 14,995 driver lap records and 521 pit records. The archive reported 1,201 ready and 98 failed source partitions. Counts keep changing. The archive was observed advancing through Miami 2023 telemetry, and the incremental processing worker reported a recent heartbeat. Its separate lock and atomic publication leave acquisition and readable indexes operational. The worker adopted Bahrain and built indexes for Saudi Arabia, Australia and Azerbaijan. Monaco's manually built index also remains available.

Use `GET /api/v1/processing` to distinguish heartbeat freshness and recorded builds. Ingestion can continue independently. The processor only materializes ready race indexes. It does not continuously adjudicate evidence, author research or train models.

## Findings

Bahrain 2023 yielded 46,395.397 eligible driver-seconds from 20 drivers after excluding provider-reported lapped or unsupported intervals, opening laps, pit-adjacent laps, caution-adjacent laps and gaps over five seconds. In the retained denominator, the shares within 0.5, 1.0 and 1.5 seconds were 3.05%, 17.46% and 27.67%. These are supported-time shares, not encounter counts or conversion rates. The source interval measures time to the car ahead. It does not by itself establish that car's identity or attacking intent. The eligibility restrictions select for well-observed, lead-lap running. [OpenF1 interval documentation](https://openf1.org/docs/#intervals)

Matched same-race teammate pace yielded 196 comparable pairs across eight Bahrain teams and 332 across six Monaco teams. Separate same-compound age-gap comparisons cover 44 Bahrain pairs across six teams and 48 Monaco pairs from one team. The study reports matched cohorts and lap-block sensitivity, with no causal tyre attribution. [Pace methodology](research/PACE_METHODOLOGY.md)

Jeddah 2023 contains 168 provider candidates, with seven selected passes and two pit-cycle changes corroborated by the race report. Stroll's retirement and the ensuing safety car have independent FIA support. The FIA circuit map establishes 27 turn numbers and Formula 1 lists 6.174 km. The local trajectory is observational. The public marker endpoint returned HTTP 403 here, so coordinate registration is intentionally empty. [Formula 1 race report](https://www.formula1.com/en/latest/article/perez-fends-off-verstappen-to-win-action-packed-saudi-arabian-gp-as-alonso.329xV14gKVrf1iU6dOkISI.329xV14gKVrf1iU6dOkISI) · [FIA race report](https://www.fia.com/news/f1-perez-wins-jeddah-verstappen-recovers-p2-alonso-third) · [FIA circuit map](https://www.fia.com/sites/default/files/decision-document/2023%20Saudi%20Arabian%20Grand%20Prix%20-%20Event%20Notes%20-%20Circuit%20Map%20V4.pdf)

## Reproduction

```sh
.venv/bin/python -m research.processing --watch --interval 120 --limit 1
.venv/bin/python -m research.encounters 2023 1
.venv/bin/python -m research.pace 2023 1
.venv/bin/python -m research.pace 2024 8
.venv/bin/python -m research.track_registration 2023-2 --reference-only
.venv/bin/python -m research.events --season 2023 --round 2 --session 7779
.venv/bin/python -W error::ResourceWarning -m unittest discover -s backend
.venv/bin/python -W error::ResourceWarning -m unittest discover -s research/tests
```

Skip starting a duplicate watcher if one already holds the processing lock. Live smoke tests covered processing state, Bahrain exposure and pace, Jeddah geometry and adjudication, and newly indexed Australian coverage. Existing endpoint names remain available. No frontend application changes were made.

## Next execution gates

Expand the adjudication protocol to a blinded race- and lap-stratified set of positive and negative footage or timing evidence. Keep selected case corroboration separate from detection metrics. Align independent geometry for further circuits, then combine calibrated track progress and pit state with synchronized intervals to identify actual driver pairs and location-specific exposure. Fit a transparent baseline only when those labels support chronological validation. Finish authorized 2022 telemetry acquisition where feasible, reconcile unsupported race channels, and exercise the completion registry against verified datasets before any completion claim.
