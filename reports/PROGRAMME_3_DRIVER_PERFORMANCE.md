# Programme 3 — Driver vs Constructor Performance Separation & Identifiability Limits

**Partition & Scope:** Strictly 90 dev races (`n = 1,745` driver-race clean pace medians: `1,322` in `2022–2024`, `423` in `2025 R01–R22`). Reproducible module: [`p3_driver_performance.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p3_driver_performance.py).

![Driver Separability & Teammate Contrasts](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p3_driver_separability.png)

## 1. Forensic Diagnosis: Why V5 AKM Separation Failed Validation

In V5's out-of-sample `2025 R01–R22` run ([v4_1_v5_real_validation.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/registry/v4_1_v5_real_validation.json)), `DriverConstructorSeparationModel` produced `RMSE = 2.1661s` (`2.1659s` in full panel recompute) and failed both `ADV-12A` simple baselines (`raw_driver_mean` MSE `4.3653` vs V5 `4.6920`, `-7.48%` skill) alongside `ADV-06` concentration checks on `silverstone` and `BOR`. Notice an important statistical distinction: **`ADV-06` flagged `silverstone` (`excess MSE = -7.87`) and `BOR` (`excess MSE = -4.46`) as *protective* groups where V5 actually outperformed the baseline**, causing aggregate skill to collapse once removed—whereas V5's actual worst excess-MSE failures occurred at **`hungaroring` (`+4.49`), `vegas` (`+3.73`), `monaco` (`+2.34`)**, and on drivers **`COL` (`+5.62`), `GAS` (`+2.87`), `OCO` (`+2.08`)**!

Our decomposition isolates **four root structural failures**:

1. **Unseen `constructor@season` Zero-Reset:** Parameterizing car quality by `(constructor_id, season)` resets every `constructor@2025` node to `0.0` before `2025` begins while still applying noisy `(constructor, circuit)` effects fitted on `2022–2024`. Simply carrying forward each canonical team's **`2024` mean residual** improves 2025 all-race RMSE (`2.1659s -> 2.0491s`, beating raw driver `2.0893s`) and cuts dry-race RMSE (`1.5809s -> 1.3307s`).
2. **Wet-Race & Interrupted-Race Heavy Tails:** Excluding verified wet races reduces `V5 AKM` RMSE by `-27.0%` (`2.1659s -> 1.5809s`) and `Carry-2024` RMSE to `1.3307s`.
3. **Constructor Lineage Fragmentation across 2022–2024 (`0` unseen strings in 2025):** Team rebrands (`alfa_romeo` $\to$ `alfa` $\to$ `sauber`; `alphatauri` $\to$ `rb`; `red_bull` $\to$ `red_bull_racing`; `haas` $\to$ `haas_f1_team`) fracture `(constructor, circuit)` lookups across 2022–2024 (`car_season_components = 2`), though unification alone leaves `car_season` reset intact (`team_lineage_components = 1`).
4. **Low Driver Signal Share (`0.77%` incremental $R^2$):** Across `n = 1,323` dry dev driver-races:
   - **`constructor@season` explains `9.61%`** of overall race-median residual variance.
   - **Within-car driver effects add only `0.77%`** (`R^2_total = 0.1038`), leaving **`89.62%` unexplained race-specific strategy/traffic/fuel variance**.

## 2. Strictly Point-Identified Teammate Contrasts (with Student-$t$ CIs & BY-FDR)

Comparing teammates within identical `(race_id, canonical_team)` cancels car updates, track layout, weather, and fuel-burn trends. Applying exact **Student-$t_{n-1}$ 95% CIs** and **Benjamini–Yekutieli FDR** across all matched dry pairs reveals:
- Only **`2` pairs survive conservative BY-FDR (`q <= 0.05`)**: **`ALB vs LAT` (`2022 Williams`)** and **`TSU vs VER` (`2025 Red Bull`)**!
- Remaining classic gaps (`DEV vs TSU`, `ALB vs SAR`, `ALO vs STR`, `ANT vs RUS`, `NOR vs PIA`, `PER vs VER`) pass nominal unadjusted $p < 0.05$ with synchronized Qualifying gaps, and should be treated as **exploratory directional contrasts** (`BY q = 0.57–0.61`) until confirmed across more races:

| Team Lineage | Season | Driver A vs B | Dry Races | Race Pace $\Delta_{A-B}$ (`t` 95% CI) | Raw $p$ | **`BY q`** | Quali $\Delta_{A-B}$ |
|---|---|---|---:|---:|---:|---:|---:|
| `williams` | 2022 | `ALB vs LAT` | 15 | **`-0.6198 s`** (`[-0.882, -0.358]`) | `0.00017` | **`0.0291`** | `-1.1702 s` |
| `red_bull_lineage` | 2025 | `TSU vs VER` | 13 | **`+1.1152 s`** (`[+0.610, +1.621]`) | `0.00043` | **`0.0368`** | `+1.2279 s` |
| `rb_lineage` | 2023 | `DEV vs TSU` | 8 | `+0.6394 s` (`[+0.195, +1.084]`) | `0.01141` | `0.5733` | `+1.7444 s` |
| `williams` | 2024 | `ALB vs SAR` | 9 | `-0.3941 s` (`[-0.682, -0.107]`) | `0.01340` | `0.5733` | `-0.6655 s` |
| `aston_martin` | 2023 | `ALO vs STR` | 16 | `-0.3776 s` (`[-0.680, -0.076]`) | `0.01769` | `0.6055` | `-1.1885 s` |
| `mercedes` | 2025 | `ANT vs RUS` | 15 | `+0.2843 s` (`[+0.041, +0.528]`) | `0.02529` | `0.6717` | `+0.7331 s` |
| `mclaren` | 2024 | `NOR vs PIA` | 19 | `-0.3427 s` (`[-0.651, -0.034]`) | `0.03140` | `0.6717` | `-0.1768 s` |

## 3. Explicit Non-Separability Boundaries from Public Data

Cross-team absolute driver rankings, engine-vs-aero efficiency splits, fuel-saving lift-and-coast targets, and asymmetric teammate chassis upgrades **cannot** be reliably separated using public race timing/OpenF1 data alone.
