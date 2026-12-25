# Archive coverage and research

The December 2026 workstation build combines race and qualifying
classifications from F1DB v2026.23.0 and Jolpica with observed timing from
FastF1 and OpenF1. F1DB supplies source records for events without lap timing.
See the [README](../README.md) for the pinned download and the commands to
rebuild or extend the archive.

| Season | Classified races | Races with lap timing | Lap records | Races with telemetry |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 22 | 22 | 23,577 | 22 |
| 2023 | 22 | 22 | 24,479 | 0 |
| 2024 | 24 | 7 | 7,044 | 0 |
| 2025 | 24 | 3 | 3,150 | 0 |
| 2026 | 23 | 1 | 1,008 | 0 |
| **Total** | **115** | **55** | **59,258** | **22** |

FastF1 provides **18,497,818 full car and position telemetry samples** across
all **22 Grands Prix of the 2022 season** (`372 MB` of Parquet), yielding
**367 physically validated corner rows across 22 circuits** (`data_invariants.py`:
8/8 checks passing, 0 violations). The archive also holds **2,345 race
classification entries** and **2,339 qualifying entries**. Result coverage does
not imply telemetry coverage; 2022 uses FastF1 while 2023–2026 lap records come
from OpenF1.

## Study results

All six studies were re-run after fixing case-sensitive lapped-finisher
filtering, encounter censoring (`INTERRUPTED_PIT` / `RACE_END_OR_DNF`), yellow/SC
overtake contamination, straight-vs-corner attribution, race-level `(season, round)`
grouping, and race-cluster-robust standard errors.

| Study | Observed result |
| --- | --- |
| **RES-001** Tyre freshness | Across **5,294 resolved on-track battles** (`1,273` censored: `1,009` `INTERRUPTED_PIT`, `264` `RACE_END_OR_DNF`), attackers with tyres at least five laps fresher converted **74.1%** (`n=983`, 95% CI `[71.2%, 76.7%]`) vs **24.6%** for comparable-age tyres (`n=3,393`, 95% CI `[23.1%, 26.0%]`). Race-clustered permutation **p = 0.0005** (within-race mean lift **+51.7 pp**, `53` paired races; BH `q = 0.00075`). |
| **RES-002** Corner attribution | Across **308 telemetry-supported passes** with detected closing onset (`186` excluded due to short lookback) spanning **22 independent races**, **227 (73.7%)** originated at a different corner upstream from pass completion vs `81` at the same corner. 95% CI `[68.5%, 78.3%]`, race-cluster SE `0.0348`, **race-level p = 3×10⁻⁶** (BH `q = 6×10⁻⁶`, Holm `p = 9×10⁻⁶`, `VALIDATED`). Top pairs: Interlagos T15→T1 (`15`), Red Bull Ring T2→T3 (`8`), Monza T1→T2 (`6`), Yas Marina T8→T9 (`6`), Imola T1→T2 (`6`), Hungaroring T1→T2 (`5`), COTA T13→T14 (`5`). |
| **RES-003** Defence | Defenders retained position in **69.2%** of **5,294 resolved encounters** (`1,273` censored reported separately). Top defender (`VER`, `n=198`): **92.9%** (Wilson 95% CI `[88.5%, 95.7%]`). Car speed and ERS confound individual driver estimates. |
| **RES-004** Grid vs finish | Starting grid and finishing position had Spearman **rho = 0.770** across **1,924 classified finishes** (`2022–2026`, case-insensitive lapped finishers restored; excludes formation-lap accidents and pit-lane starts). Per-season rho: 2022 `0.742` (`n=357`), 2023 `0.705` (`n=360`), 2024 `0.825` (`n=411`), 2025 `0.788` (`n=399`), 2026 `0.778` (`n=397`). |
| **RES-005** Circuit conversion | Observed encounter conversion across **25 circuits** (grouped by unique `(season, round_number)`) ranged from **12.8%** (Monaco, `97.5` enc/race across 2 races) to **31.1%**. Timing coverage and sample sizes differ by circuit. |
| **RES-006** Pit-lane time | Across **799 finisher observations** (`83` DNFs separated) in **49 races**, race-demeaned pit-lane duration slope is **−0.312 pos/s** (cluster-robust SE `0.132`, `r = −0.129`, **cluster p = 0.0227**, naive `p = 0.00025`). Previously unadjusted pooling masked this association across circuits and DNFs. |

The model tournament registered **19 model entries** (`ovt-hgb-v1`: ROC-AUC `0.8948`, Brier `0.0689`, ECE `0.0090`; `lap-green-ridge-v1`: MAE `744.7 ms`, RMSE `2,666.3 ms`, beating persistence `782.8 ms` / `3,462.9 ms`; `out-hgb-v1`: ROC-AUC `0.9143`, Brier `0.1127`, ECE `0.0182`) and **both leakage audit suites passed** (`9/9` and `14/14` strict checks, `0` failed, `0` `NOT_VERIFIABLE`). Registration records candidates and stages; it does not establish out-of-sample performance on future regulation eras.

## Corner overtake attribution (2022 full telemetry sample)

Using apex-zone attribution (`<= 260 m` from a registered apex, scoped to `session_code='R'`, yellow/SC/VSC/red passes excluded), straight-segment passes stay explicitly in `straight_or_unattributed_overtakes`:

| Circuit (2022 Race) | Apex-zone passes | Straight / unattributed | Top corner(s) |
| --- | ---: | ---: | --- |
| Red Bull Ring | 46 | 5 | T3 (`18`, `15.80/1k`), T2 (`11`, `9.77/1k`), T4 (`8`, `7.01/1k`) |
| Bahrain | 37 | 7 | T1 (`11`, `12.82/1k`), T4 (`6`, `6.99/1k`), T11 (`5`, `5.83/1k`) |
| Interlagos | 33 | 17 | Subida dos Boxes → Senna S primary corridor |
| Monza | 29 | 17 | T1 (`15`, `20.00/1k`), T2 (`7`, `9.33/1k`), T8 (`3`, `4.00/1k`) |
| Spa-Francorchamps | 28 | 12 | Les Combes T5 (`16`, `25.44/1k`), La Source T1 (`7`, `11.13/1k`); Eau Rouge T2 & Raidillon T3: **0** |
| Silverstone | 17 | 1 | Brooklands T6 (`5`, `7.62/1k`), Village T3 (`3`, `4.57/1k`), The Loop T4 (`2`, `3.05/1k`) |
| Monaco | 2 | 0 | T5 (`1`), T13 (`1`) |

Sources: [F1DB v2026.23.0](https://github.com/f1db/f1db/releases/tag/v2026.23.0),
[Jolpica F1](https://github.com/jolpica/jolpica-f1), [FastF1](https://docs.fastf1.dev/),
[OpenF1](https://openf1.org/).

## Lap-time comparison and replay evidence

Observed window-transplant counterfactuals now cover **all 22 telemetry-backed
2022 Grands Prix** via `/api/v1/telemetry/counterfactual` (and `/races`). Each
comparison replaces a bounded window on one clean lap with another observed
traversal by the same driver, cross-filtered against DuckDB (`track_status == '1'`,
no pit-in/out laps) and matched on compound and boundary speeds within `5 km/h`
(`>= 3` matching donors required). Responses expose the full donor-pool
distribution (`min`, `p25–p75` IQR, `median`, `max`), the **winner’s-curse gap**
between best donor and median donor, traffic/tyre-age/fuel gaps, and `±10 m`
cut-point jitter across the full matched pool.

Example (2022 Silverstone Turn 3, `LEC` L38 vs L44): best donor delta `−0.335 s`
across `8` clean `HARD`-compound donors, median `−0.119 s` (winner’s-curse gap
`0.216 s`), `sign_robust = false`. Example (2022 Monaco Sector 2, `PER`):
best `+0.136 s` vs median `+0.943 s` across `14` donors (winner’s-curse gap
`0.807 s`).

The replay timeline reports recorded pit-in laps (correcting OpenF1’s pit-in
stint/compound shift using `lap_number - 1` pre-stop state), comparable pit
durations, yellow/SC/VSC/red-flag stoppage context (detecting mass `>300 s`
stoppages), and strictly scopes overtakes to `session_code='R'`. Team motives
remain unknown unless a source records them.
