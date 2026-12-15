# Programme 2 — Scientific Overtaking & Competitive Encounter Intelligence

**Partition & Corpus Accounting:** Evaluated strictly on **`10,632` competitive encounters** (`2,486` converted = `23.38%`, `6,361` defended = `59.83%`, `1,785` `INTERRUPTED_PIT` = `16.79%`; resolved-only defence rate excluding pit interruptions = **`71.90%`**) and **`3,360` classified genuine on-track overtakes** across the 90 dev races (`2022-01..2025-22`). Corpus-wide totals in the frozen registry (`13,737` encounters; `4,499` genuine passes) include `3,105` encounters and `1,139` passes in the sealed 25-race Codex holdout, which remain untouched. Reproducible module: [`p2_overtaking_science.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p2_overtaking_science.py).

![Encounter Conversion & Defence Credible Bounds](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p2_overtaking_science.png)

## 1. Multivariate Conversion Decomposition (`CR1` Race-Clustered SEs)

Fitting a logistic conversion model across **`n = 10,554` encounters clustered across `90` dev races** (pseudo-$R^2 = 0.3854$) isolates independent conversion drivers while controlling simultaneously for car-race median clean pace (`def_pace_s - att_pace_s`), tyre freshness (`defender_age - attacker_age`), compound softness differential, proximity, closing rate, and leave-one-race-out (`LORO`) circuit conversion difficulty:

| Covariate | Log-Odds $\hat{\beta}$ | Odds Ratio | Race-Clustered `SE` | $z$-stat | $p$-value |
|---|---:|---:|---:|---:|---:|
| **Entry Gap** (per `+0.5 s`) | `-1.0310` | **0.3567** | `0.0516` | `-19.97` | `< 1e-6` |
| **Closing Rate** (per `+0.1 s/s`) | `+0.7915` | **2.2066** | `0.0414` | `+19.13` | `< 1e-6` |
| **Car Pace Advantage** (`def - att`, per `+1.0 s/lap`) | `+1.0112` | **2.7489** | `0.0964` | `+10.49` | `< 1e-6` |
| **Attacker Tyre Freshness** (per `+5` laps) | `+0.3537` | **1.4243** | `0.0346` | `+10.21` | `< 1e-6` |
| **Circuit LORO Conversion Rate** (per `+0.10`) | `+0.4375` | **1.5489** | `0.1616` | `+2.71` | `0.0068` |
| **Compound Softness Advantage** (`+1` step) | `+0.1460` | **1.1572** | `0.0727` | `+2.01` | `0.0447` |

*Methodological Caveat:* `car_pace_advantage_s` aggregates clean laps across the whole race (`constructor_id`), making it an observational race-level machinery control rather than a strictly real-time prospective feature.

## 2. Exposure-Normalized Corner Conversion vs Origin Creation

Across `2,709` genuine passes with both telemetry origin and completion corners mapped:
- **`86.27%`** originate at least one corner **upstream** of completion (`lag 1`: `937`, `lag 2`: `412`, `lag 3`: `506`, `lag 4`: `281`, `lag 5–7`: `184`, `lag >= 8`: `17` vs **`13.73%` (`372`)** direct braking passes at lag `0`).
- Normalizing per `1,000` corner passages (`passages >= 2,000`) exposes distinct functional roles:
  - **Completion Hubs (per 1k passages):** `spa_T5` (`16.65`, `93.2%` enc. conv.), `yas_marina_T6` (`15.12`), `rodriguez_T1` (`14.79`), `catalunya_T1` (`14.66`).
  - **Origin Creation Hubs (per 1k passages):** `vegas_T13` (`61.81 / 1k` creations vs `2.58 / 1k` completions), `yas_marina_T6` (`42.94 / 1k`).
  - **Circuit Conversion Extremes:** Highest `jeddah` (`29.40%`), `catalunya` (`27.82%`), `yas_marina` (`27.77%`) vs lowest `monaco` (`10.06%`), `marina_bay` (`17.63%`), `zandvoort` (`19.53%`).

## 3. Kleinman Empirical-Bayes Ratings & Year-over-Year Persistence Null Finding

Using Kleinman-weighted Beta-Binomial shrinkage with exact **95% Beta posterior credible intervals** (and disclosing `1,785` `INTERRUPTED_PIT` encounters which code `defended=0` and `converted=0` in raw tallies):
- **Attacking Shrinkage Prior ($\alpha_0 = 7.55, \beta_0 = 24.75$):** `VER` `41.60%` (`n=307`), `PER` `38.08%` (`n=336`), `HAM` `34.23%` (`n=515`), `LEC` `30.52%` (`n=395`), `SAI` `29.88%` (`n=461`).
- **Disadvantaged Defence ($\ge 2$ laps older tyres OR $\ge 0.15\text{ s/lap}$ slower car; prior $\alpha_0 = 22.63, \beta_0 = 31.58$):** `VER` **`58.43%`** (`95% CrI [51.25%, 65.43%], n=130`), `BEA` `54.39%` (`[46.04%, 62.62%], n=83`), `ANT` `51.46%` (`[41.91%, 60.97%], n=50`), `LEC` `50.45%`, `RUS` `47.92%`.

**Negative Skill-Persistence Finding:** Correlating covariate-adjusted driver residuals in season $t$ vs $t+1$ (pooled driver-year pairs across `~20` repeat drivers) yields:
- **Attacking residual persistence (`n = 56` pairs):** $r = 0.2464$ ($p = 0.0671$), Spearman $\rho = 0.2525$ ($p = 0.0605$).
- **Disadvantaged-defence residual persistence (`n = 55` pairs):** $r = -0.0605$ ($p = 0.6610$), Spearman $\rho = -0.0421$ ($p = 0.7604$).
Once entry gap, closing speed, tyre delta, car pace, and circuit difficulty are controlled, raw defence percentages do **not** reflect a statistically identifiable invariant driver defensive skill—unobserved ERS deployment, straight-line wing trim, and pit-interruption timing dominate residual variation.
