# Archive coverage and research

The December 2026 workstation build combines race and qualifying
classifications from F1DB v2026.23.0 and Jolpica with observed timing from
FastF1 and OpenF1. F1DB supplies source records for events without lap timing.
See the [README](../README.md) for the pinned download and the commands to
rebuild or extend the archive.

| Season | Classified races | Races with lap timing | Lap records | Races with telemetry |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 22 | 22 | 23,577 | 2 |
| 2023 | 22 | 22 | 24,479 | 0 |
| 2024 | 24 | 7 | 7,044 | 0 |
| 2025 | 24 | 3 | 3,150 | 0 |
| 2026 | 23 | 1 | 1,008 | 0 |
| **Total** | **115** | **55** | **59,258** | **2** |

FastF1 provides 1,013,547 telemetry samples for the 2022 British Grand Prix
and 714,432 for the 2022 Belgian Grand Prix. The archive also has 2,345 race classification entries and
2,337 qualifying entries. Result coverage does not imply telemetry coverage.

## Study results

| Study | Observed result |
| --- | --- |
| Tyre freshness | Across 6,536 encounters, attackers with tyres at least five laps fresher converted 57.3%, compared with 20.0% for comparable-age tyres. The comparison is observational. |
| Corner attribution | Of 70 telemetry-supported passes with a detected closing onset, 53 were assigned to a different corner from completion. With two race clusters, this is preliminary and no race-level significance result is reported. |
| Defence | Defenders retained position in 59.0% of 6,536 encounters. Individual-driver comparisons have wider uncertainty. |
| Grid versus finish | Starting grid and finishing position had Spearman correlation 0.768 across 1,542 eligible classified finishes. |
| Circuit conversion | Observed conversion rates across 25 circuits ranged from 15.6% to 30.9%. Timing coverage and sample sizes differ by circuit. |
| Pit-lane time | The correlation between average pit-lane duration and positions gained was inconclusive across 882 driver-race observations (r = −0.030, p = 0.3721). |

The model tournament registered 19 model entries and both leakage audit
suites passed. Registration records the tournament candidates and their
stages. It does not make every candidate operational or establish performance
on a future race.

## Spa case study

In the 2022 Belgian Grand Prix sample, the completion-corner algorithm
assigned zero genuine passes to Eau Rouge (Turn 2) and Raidillon (Turn 3).
Each corner had 792 sampled driver-lap passages. It assigned 26 passes to
Les Combes (Turn 5), or 32.83 per 1,000 sampled passages. One genuine pass
had no corner assignment. The algorithm maps a crossing to the nearest
numbered corner, so a pass completed on an adjacent straight can be
counted in that corner’s group. These are results for one race.

Sources: [F1DB v2026.23.0](https://github.com/f1db/f1db/releases/tag/v2026.23.0),
[Jolpica F1](https://github.com/jolpica/jolpica-f1), [FastF1](https://docs.fastf1.dev/),
[OpenF1](https://openf1.org/).

## Lap-time comparison and replay evidence

The Silverstone what-if replaces a bounded window on one 2022 race lap with
another observed traversal by the same driver. It matches entry and exit speeds
within 5 km/h and requires at least three matching laps. The rest of the lap is
held fixed. The displayed sensitivity range covers the matched alternatives and
variation in where the timing window starts and ends. Traffic, fuel, tyre state,
and downstream effects can differ, so the result is a conditional estimate.

The replay timeline reports recorded pit-in laps, compounds, comparable pit
durations, and nearby race-control messages. In-lap flags establish context, not
the timing of a flag at pit entry. Team motives remain unknown unless a source
records them.
